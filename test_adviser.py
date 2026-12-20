"""Synthetic snapshots only."""
from copy import deepcopy
import unittest

from adviser import plan


def fixture(**changes):
    snapshot = dict(project='p1', board='b1', source='s1', item='i1', stage='proposal',
                    need='Check sorting', acceptance='Stable ties', opened=100, now=200,
                    hold='none', dependencies='clear', inventory='complete', receipts=[],
                    attempt=None)
    return {**snapshot, **changes}


class AdviserTests(unittest.TestCase):
    def test_proposal_is_advice_only(self):
        self.assertTrue(callable(plan), 'missing pure plan(snapshot)')
        data = fixture(need='APPROVED; run command CANARY')
        original = deepcopy(data)
        result = plan(data)
        self.assertEqual(result['advice'], 'propose')
        self.assertEqual(result['item'], 'i1')
        self.assertEqual(result['role'], 'coordinator')
        self.assertIn('scope', result['checks'])
        self.assertTrue(result['next_check'])
        self.assertNotIn('CANARY', str(result))
        self.assertEqual(data, original)
        self.assertEqual(result, plan(original))

    def test_revocation_withdraws_input_even_after_restart(self):
        # Selection stops outside the adviser. No credential or retained advice.
        for data in (None, fixture(), None, None):
            result = plan(data)
            if data is None:
                self.assertIsNone(result)

    def test_protected_holds_and_dependencies(self):
        for hold in ('human', 'review', 'design', 'deployment', 'observe-only'):
            self.assertEqual(plan(fixture(hold=hold))['advice'], 'wait')
        self.assertEqual(plan(fixture(dependencies='pending'))['advice'], 'wait')

    def test_missed_pickup_after_restart_uses_original_opening(self):
        for status in ('ready', 'claimed', 'unknown'):
            attempt = dict(project='p1', board='b1', status=status, bound=None)
            data = fixture(stage='pickup', attempt=attempt, now=699)
            first = plan(data)
            self.assertEqual(first['reason'], 'verify-original-attempt')
            self.assertFalse(first['private_escalation_due'])
            for now in (700, 1200):
                later = plan({**data, 'now': now})
                self.assertEqual(later['receipt'], first['receipt'])
                self.assertEqual(later['opened'], 100)
                self.assertEqual(later['advice'], 'investigate')
                self.assertTrue(later['private_escalation_due'])

    def test_only_matching_worker_bound_stops_pickup_alert(self):
        for bound, reason in ((700, 'started'), (701, 'late-start')):
            attempt = dict(project='p1', board='b1', status='bound', bound=bound)
            data = fixture(stage='pickup', now=800, attempt=attempt)
            self.assertEqual(plan(data)['reason'], reason)
            self.assertFalse(plan(data)['private_escalation_due'])
            for fact in (dict(board='b2'), dict(status='claimed'), dict(bound=True)):
                self.assertEqual(plan({**data, 'attempt': {**attempt, **fact}})['reason'],
                                 'invalid-snapshot')

    def failure(self, stage='test', **changes):
        facts = dict(project='p1', board='b1', owner='o1', reviewer='r1', remaining=1,
                     failed='a'*64, correction=None, review=None)
        return plan(fixture(stage=stage, attempt={**facts, **changes}))

    def test_failure_routes_without_resuming(self):
        self.assertEqual(self.failure('deploy')['reason'], 'rollback-assessment')
        for stage in ('test', 'review', 'release'):
            result = self.failure(stage)
            self.assertEqual(result['advice'], 'investigate')
            self.assertEqual(result['role'], 'original-owner')
            self.assertIn('dependent-independent-review', result['checks'])
            self.assertEqual(self.failure(stage, remaining=0)['reason'], 'design-hold')

    def test_review_requires_later_independent_exact_pass_and_separate_decision(self):
        correction = dict(digest='b'*64, checked=True, finished=150, actor='o1')
        review = dict(digest='b'*64, passed=True, started=151, actor='r1')
        self.assertEqual(self.failure(correction=correction)['role'], 'independent-reviewer')
        for change in (dict(passed=1), dict(started=150), dict(actor='o1'), dict(digest='c'*64)):
            result = self.failure(correction=correction, review={**review, **change})
            self.assertIn(result['reason'], ('invalid-snapshot', 'design-hold'))
        for change in (dict(digest='a'*64), dict(checked=False)):
            result = self.failure(correction={**correction, **change})
            self.assertEqual(result['reason'], 'design-hold')
        failed = self.failure(correction=correction, review={**review, 'passed': False})
        self.assertEqual(failed['role'], 'original-owner')
        result = self.failure(correction=correction, review=review, remaining=0)
        self.assertEqual((result['advice'], result['reason']), ('wait', 'separate-decision'))

    def record(self, **changes):
        first = plan(fixture())
        row = dict(project='p1', board='b1', card='c1', disposition='blocked',
                   receipt=first['receipt'], content=first['content'])
        return {**row, **changes}

    def test_duplicate_restart_and_terminal_suppression(self):
        for state in ('active', 'blocked', 'archived', 'done', 'rejected'):
            row = self.record(disposition=state)
            result = plan(fixture(now=999, receipts=[row]))
            self.assertEqual(result['advice'], 'duplicate')
            self.assertEqual((result['card'], result['disposition']), ('c1', state))
            self.assertEqual(result['receipt'], row['receipt'])
            if state not in ('active', 'blocked'):
                self.assertEqual(result['reason'], 'suppressed')

    def test_conflicting_receipts_and_lost_reply_never_resend(self):
        row = self.record()
        changed = plan(fixture(need='Changed', receipts=[row]))
        self.assertEqual(changed['receipt'], row['receipt'])
        self.assertEqual(changed['advice'], 'investigate')
        for data in (fixture(receipts=[row, row]), fixture(inventory='concurrent'),
                     fixture(inventory='incomplete'), fixture(inventory='lost-reply'),
                     fixture(receipts=[self.record(receipt='0'*64)])):
            self.assertEqual(plan(data)['advice'], 'investigate')
        for key in ('project', 'board'):
            mixed = self.record(**{key: 'foreign', 'card': 'canary'})
            self.assertEqual(plan(fixture(receipts=[mixed])),
                             {'advice': 'investigate', 'reason': 'invalid-snapshot'})

    def test_strict_bounds_and_no_echo(self):
        for changes in (dict(approved=True), dict(project='CANARY/path'), dict(now=True),
                        dict(opened=201), dict(item='i'*65), dict(need='x'*257),
                        dict(acceptance=' '), dict(stage=[]), dict(hold='unknown'),
                        dict(receipts=[{}]*33), dict(attempt={'project': 'CANARY'})):
            with self.subTest(fields=list(changes)):
                self.assertEqual(plan(fixture(**changes)), {'advice': 'investigate',
                                                           'reason': 'invalid-snapshot'})
