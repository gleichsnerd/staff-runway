"""Read one minimized snapshot from stdin. Never act on the result."""
import json
import sys

if __package__:
    from .adviser import plan
else:
    from adviser import plan


def setup(parser):
    parser.description = 'Read a single JSON snapshot from stdin (64 KiB maximum).'


def _unique(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError('duplicate key')
    return row


def run(_args=None):
    try:
        data = sys.stdin.buffer.read(65537)
        if len(data) > 65536:
            raise ValueError('too large')
        result = plan(json.loads(data.decode('utf-8'), object_pairs_hook=_unique))
    except (ValueError, RecursionError, OSError):
        result = {'advice': 'investigate', 'reason': 'invalid-snapshot'}
    if result is not None:
        result['plannerDecision'] = {
            'propose': 'consider-blocked', 'duplicate': 'preserve',
            'wait': 'defer', 'investigate': 'reconcile',
        }.get(result['advice'], 'reconcile')
    print(json.dumps(result, sort_keys=True))
    if result and result['reason'] == 'invalid-snapshot':
        raise SystemExit(2)


if __name__ == '__main__':
    run()
