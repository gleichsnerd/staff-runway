"""End-to-end checks for the read-only adviser entrypoint."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class AdviceCLI(unittest.TestCase):
    def invoke(self, raw, status=0):
        script = Path(__file__).resolve().with_name('advice_cli.py')
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run([sys.executable, '-B', str(script)], cwd=folder,
                                    input=raw, capture_output=True, timeout=10)
            self.assertEqual(list(Path(folder).iterdir()), [])
        self.assertEqual(result.returncode, status, result.stderr[:150])
        self.assertNotIn(b'CANARY', result.stdout + result.stderr)
        return json.loads(result.stdout)

    def test_restart_and_withdrawal(self):
        item = dict(project='demo', board='demo', source='note', item='one', stage='proposal',
                    need='CANARY', acceptance='Show counts', opened=10, now=11, hold='none',
                    dependencies='clear', inventory='complete', receipts=[], attempt=None)
        data = json.dumps(item).encode()
        first = self.invoke(data)
        self.assertEqual(first['advice'], 'propose')
        self.assertIsNone(self.invoke(b'null'))
        self.assertEqual(first, self.invoke(data))
        item['hold'] = 'human'
        self.assertEqual(self.invoke(json.dumps(item).encode())['advice'], 'wait')

    def test_invalid_input(self):
        for data in (b'', b'CANARY', b'null null', b'\xff', b'{"x":1,"x":2}',
                     b'[' * 5000, b' ' * 65537 + b'null', b'{"approved":true}'):
            with self.subTest(length=len(data)):
                self.assertEqual(self.invoke(data, 2)['reason'], 'invalid-snapshot')
