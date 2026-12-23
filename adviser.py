"""Stateless advice for one minimized fixture item. Never a permission check.

The coordinator selects fresh, sanitized facts and retains all routing and
consent decisions. Opaque references only; no titles, commands or excerpts
are returned. Times are integer seconds on the same injected clock.
For recovery, source/item identify the workflow/original attempt. Nested
facts belong to that attempt only. 'failed' is the rejected digest before
the supplied correction; remaining counts additional corrections available.
"""
from hashlib import sha256
import json
import re


def _fields(row, names):
    expected = names.split()
    return (type(row) is dict and len(row) == len(expected)
            and all(type(k) is str and len(k) <= 24 and k in expected for k in row))


def _ref(value):
    return type(value) is str and 1 <= len(value) <= 64 and re.fullmatch('[a-z0-9_-]+', value)


def _number(value):
    return type(value) is int and 0 <= value < 2**63


def _text(value):
    return type(value) is str and 1 <= len(value) <= 256 and value.isprintable() and value.strip()


def _hash(value):
    return type(value) is str and len(value) == 64 and re.fullmatch('[0-9a-f]+', value)


def _scoped(s, row):
    return all(_ref(row[k]) and row[k] == s[k] for k in ('project', 'board'))


def _record(s, row):
    return (_fields(row, 'project board card disposition receipt content') and _scoped(s, row)
            and _ref(row['card']) and _hash(row['receipt']) and _hash(row['content'])
            and _ref(row['disposition'])
            and row['disposition'] in ('active', 'blocked', 'archived', 'done', 'rejected'))


def _attempt(s):
    a = s['attempt']
    if s['stage'] == 'proposal':
        return a is None
    if s['stage'] == 'pickup':
        if not (_fields(a, 'project board status bound') and _scoped(s, a) and _ref(a['status'])):
            return False
        if a['status'] == 'bound':
            return _number(a['bound']) and s['opened'] <= a['bound'] <= s['now']
        return a['status'] in ('ready', 'claimed', 'unknown') and a['bound'] is None
    if s['stage'] not in ('test', 'review', 'release', 'deploy'):
        return False
    if not (_fields(a, 'project board owner reviewer remaining failed correction review')
            and _scoped(s, a) and _ref(a['owner']) and _ref(a['reviewer'])
            and a['owner'] != a['reviewer'] and _hash(a['failed'])
            and _number(a['remaining']) and a['remaining'] <= 2):
        return False
    c, r = a['correction'], a['review']
    if c is None:
        return r is None
    if not (_fields(c, 'digest checked finished actor') and _hash(c['digest'])
            and _ref(c['actor']) and c['actor'] == a['owner'] and type(c['checked']) is bool
            and _number(c['finished']) and s['opened'] <= c['finished'] <= s['now']):
        return False
    return r is None or (
        _fields(r, 'digest passed started actor') and _hash(r['digest'])
        and _ref(r['actor']) and r['actor'] == a['reviewer'] and type(r['passed']) is bool
        and _number(r['started']) and c['finished'] < r['started'] <= s['now']
        and r['digest'] == c['digest'])


def _valid(s):
    return (_fields(s, 'project board source item stage need acceptance opened now '
                    'hold dependencies inventory receipts attempt')
            and all(_ref(s[k]) for k in ('project', 'board', 'source', 'item', 'stage',
                                         'hold', 'dependencies', 'inventory'))
            and _text(s['need']) and _text(s['acceptance'])
            and _number(s['opened']) and _number(s['now']) and s['opened'] <= s['now']
            and s['hold'] in ('none', 'human', 'review', 'design', 'deployment', 'observe-only')
            and s['dependencies'] in ('clear', 'pending')
            and s['inventory'] in ('complete', 'incomplete', 'concurrent', 'lost-reply')
            and type(s['receipts']) is list and len(s['receipts']) <= 32
            and all(_record(s, row) for row in s['receipts'])
            and _attempt(s))


def _digest(*parts):
    return sha256(json.dumps(parts, separators=(',', ':')).encode()).hexdigest()


def _recovery(stage, a, advice):
    if stage == 'deploy':
        return advice('investigate', 'rollback-assessment', ('impact', 'deployment-hold'))
    c, r = a['correction'], a['review']
    if c is not None:
        if not c['checked'] or c['digest'] == a['failed']:
            return advice('wait', 'design-hold', ('changed-build', 'checks'))
        if r is None:
            return advice('wait', 'review-pending', ('exact-digest',), 'independent-reviewer')
        if r['passed']:
            return advice('wait', 'separate-decision', ('scope', 'fresh-coordinator-decision'))
    if not a['remaining']:
        return advice('wait', 'design-hold', ('correction-budget',))
    return advice('investigate', 'correction-needed',
                  ('changed-build', 'checks', 'dependent-independent-review'), 'original-owner')


def plan(snapshot):
    """None means no selected input (including withdrawal); never cache a decision."""
    if snapshot is None:
        return None
    s = snapshot
    if not _valid(s):
        return dict(advice='investigate', reason='invalid-snapshot')
    receipt = _digest(s['project'], s['board'], s['source'], s['item'], s['stage'])
    pickup = s['stage'] == 'pickup'
    recovery = not pickup and s['stage'] != 'proposal'
    a = s['attempt']
    binding = (a['failed'], a['owner'], a['reviewer']) if recovery else ()
    content = _digest(receipt, s['need'], s['acceptance'], binding)
    bound = s['attempt']['bound'] if pickup else None
    deadline = s['opened'] + 600

    def advice(kind, reason, checks, role='coordinator', **details):
        return dict(item=s['item'], receipt=receipt, content=content, opened=s['opened'],
                    advice=kind, reason=reason, role=role, checks=checks,
                    private_escalation_due=pickup and bound is None and s['now'] >= deadline,
                    next_check='planning-pass', **details)

    # Only candidate matches for this identity, including historical dispositions.
    rows = s['receipts']
    if s['inventory'] != 'complete' or len(rows) > 1:
        return advice('investigate', 'reconcile-only', ('history', 'outstanding-writer'))
    if rows:
        row = rows[0]
        if row['receipt'] != receipt or row['content'] != content:
            return advice('investigate', 'receipt-conflict', ('identity', 'content'))
        state = row['disposition']
        reason = 'existing' if state in ('active', 'blocked') else 'suppressed'
        return advice('duplicate', reason, ('preserve-disposition',),
                      card=row['card'], disposition=state)
    if s['hold'] != 'none' or s['dependencies'] != 'clear':
        return advice('wait', 'protected-work', ('hold', 'dependencies'))
    if pickup:
        if bound is None:
            return advice('investigate', 'verify-original-attempt', ('worker-bind', 'coverage'))
        return advice('wait', 'started' if bound <= deadline else 'late-start', ('completion',))
    if recovery:
        return _recovery(s['stage'], a, advice)
    return advice('propose', 'blocked-proposal-only',
                  ('scope', 'usefulness', 'duplicates', 'owner', 'reviewer', 'capacity', 'limits'))
