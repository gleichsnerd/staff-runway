"""Release gate: invoke the enabled plugin in a disposable Hermes home only."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def check():
    root = Path(os.environ['HERMES_HOME']).resolve()
    if not (root / '.disposable-planner-test').is_file():
        raise RuntimeError('Disposable profile marker required')
    state = root / 'staff-runway' / 'last.json'
    gate = root / 'scripts' / 'staff_runway_brief.py'
    plugin = root / 'plugins' / 'staff-runway'
    for name in ('adviser.py', 'advice_cli.py', 'staff_runway_brief.py', 'plugin.yaml', '__init__.py',
                 'upgrade_doctor.py', 'runway.py'):
        if (plugin / name).read_bytes() != Path(__file__).with_name(name).read_bytes():
            raise RuntimeError('Installed candidate mismatch: ' + name)
    example = json.loads(Path(__file__).with_name('advice.example.json').read_text())
    report = json.dumps({'checked': int(time.time()), 'wakeAgent': True})
    with state.open('x') as f:
        f.write(report)
    try:
        brief = json.loads(subprocess.check_output([sys.executable, '-B', str(gate)], timeout=15))
        if brief.get('planning') != {'contract': 1, 'command': 'runway-advise'}:
            raise RuntimeError('Scheduler did not discover the installed planner')

        def decide(snapshot, expected):
            # Never execute a command from the report or from a project snapshot.
            output = subprocess.check_output(['hermes', 'runway-advise'], timeout=30,
                                             input=json.dumps(snapshot).encode())
            result = json.loads(output)
            actual = None if result is None else (result['advice'], result['plannerDecision'])
            if actual != expected:
                raise RuntimeError('Planning decision mismatch')
            print(actual)
            return result

        proposed = decide(example, ('propose', 'consider-blocked'))
        audit = json.loads(Path(__file__).with_name('upgrade.example.json').read_text())
        audit.update(contract=brief['planning']['contract'], decision=proposed['plannerDecision'])
        for expected in (0, 1):
            checkup = subprocess.run(['hermes', 'runway-upgrade-doctor'], timeout=30,
                                     input=json.dumps(audit).encode(), capture_output=True)
            result = json.loads(checkup.stdout)
            if (checkup.returncode != expected or result['authorized'] is not False or
                    bool(result['findings']) != bool(expected)):
                raise RuntimeError('Unexpected upgrade doctor result')
            audit['decision'] = None
        match = {key: example[key] for key in ('project', 'board')}
        match.update(card='prior', disposition='archived', receipt=proposed['receipt'],
                     content=proposed['content'])
        decide(example | {'receipts': [match]}, ('duplicate', 'preserve'))
        decide(example | {'hold': 'review'}, ('wait', 'defer'))
        decide(example | {'inventory': 'incomplete'}, ('investigate', 'reconcile'))
        decide(None, None)
        if state.read_text() != report:
            raise RuntimeError('Unexpected state change')
    finally:
        if state.read_text() == report:
            state.unlink()


if __name__ == '__main__':
    check()
