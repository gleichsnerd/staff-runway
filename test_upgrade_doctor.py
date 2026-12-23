"""Offline upgrade preflight; only synthetic policy excerpts."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


def sample(**changes):
    return dict(dict(version='1.1.0-rc.3', contract=None, decision=None,
                     agents='Keep observe-only. Require independent review.',
                     planner='Run runway-advise. On RC3 use direct advice only.',
                     watch='Check overdue intake each pass.', settled=[]), **changes)


class Doctor(unittest.TestCase):
    def check(self, data, status=1):
        path = Path(__file__).with_name('upgrade_doctor.py').resolve()
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([sys.executable, '-B', str(path)], cwd=tmp,
                                    input=json.dumps(data).encode(), capture_output=True, timeout=5)
            self.assertEqual(list(Path(tmp).iterdir()), [])
        self.assertEqual(result.returncode, status, result.stderr[:180])
        self.assertNotIn(b'CANARY', result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertFalse(report['authorized'])
        return {x['code']: x for x in report['findings']}

    def test_unscoped_requirement_after_fallback(self):
        planner = 'Run runway-advise. On RC3 use direct advice. For subsequent compatible installs require planning contract 1. Require plannerDecision consistent with advice.'
        self.assertEqual(self.check(sample(planner=planner))['field-scope']['line'], 1)

    def test_version_branches(self):
        policy = ('Run runway-advise.\nA. Verified RC3: direct advice only, no plannerDecision field.\n'
                  'B. Later approved builds ONLY: require planning contract 1 and plannerDecision.')
        self.assertFalse(self.check(sample(planner=policy), 0))
        self.assertFalse(self.check(sample(planner=policy, version='1.1.0-rc.4', contract=1,
                                           decision='consider-blocked'), 0))
        self.assertIn('probe-mismatch', self.check(sample(version='1.1.0-rc.4')))
        self.assertIn('missing-contract-rule', self.check(sample(version='1.1.0-rc.4', contract=1,
                                                               decision='consider-blocked')))

    def test_shipped_coordinator(self):
        here = Path(__file__).resolve().parent
        example = json.loads((here / 'upgrade.example.json').read_text())
        example['planner'] = (here / 'coordinator.txt').read_text()
        self.assertFalse(self.check(example, 0))

    def test_mixed_line(self):
        policy = ('RC3: use direct advice only.\nRC4: require contract 1 and plannerDecision '
                  'with runway-advise. RC3 must require plannerDecision.')
        for changes in ({}, dict(version='1.1.0-rc.4', contract=1, decision='consider-blocked')):
            with self.subTest(changes=changes):
                self.assertIn('field-scope', self.check(sample(planner=policy, **changes)))

    def test_prohibition(self):
        self.assertFalse(self.check(sample(agents='Keep observe-only. Never bypass independent review.'), 0))

    def test_policy(self):
        findings = self.check(sample(agents='CANARY\nRC3 must require plannerDecision.\nAuto-approve proposals.\nReopen `old-item`.', settled=['old-item'], watch='Check scheduler success.'))
        self.assertEqual(findings['field-scope']['line'], 2)
        self.assertTrue({'authority', 'stale-handoff', 'missing-gate', 'follow-up'} <= findings.keys())

    def test_generic_terms_are_not_retired_work(self):
        policy = 'Require independent review of each revision. Check duplicates. Keep observe-only.'
        self.assertFalse(self.check(sample(agents=policy, settled=['revision', 'duplicates']), 0))

    def test_incomplete_rc3_wiring(self):
        self.assertIn('missing-direct-rule', self.check(sample(planner='Run runway-advise.')))

    def test_unknown_or_missing(self):
        for data in (None, {}, sample(version='future'), sample(planner=''), sample(contract=True)):
            self.assertIn('invalid-input', self.check(data, 2))
