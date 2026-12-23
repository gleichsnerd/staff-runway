"""Fixed consumer across plugin upgrades; only disposable profile data."""
import json
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path


HERE = Path(__file__).resolve().parent


class Planning(unittest.TestCase):
    def test_doctor_registration(self):
        from importlib.util import module_from_spec, spec_from_file_location
        from unittest.mock import Mock, patch
        spec = spec_from_file_location('test_plugin', HERE / '__init__.py')
        plugin = module_from_spec(spec)
        with patch.dict(sys.modules, {'test_plugin': plugin}):
            spec.loader.exec_module(plugin)
            host = Mock()
            plugin.register(host)
            commands = {call.args[0]: call.args[-1] for call in host.register_cli_command.call_args_list}
            self.assertIn('runway-upgrade-doctor', commands)
            self.assertIs(commands['runway-upgrade-doctor'], plugin.upgrade_doctor.run)

    def test_upgrade(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = root / 'staff-runway'
            state.mkdir()
            path = state / 'last.json'
            snapshot = dict(checked=int(time.time()), wakeAgent=False, planning='untrusted')
            path.write_text(json.dumps(snapshot))
            scripts = root / 'scripts'
            scripts.mkdir()
            gate = scripts / 'staff_runway_brief.py'
            shutil.copy(HERE / gate.name, gate)
            plugin = root / 'plugins' / 'staff-runway'
            plugin.mkdir(parents=True)
            for name in ('staff_runway_brief.py', 'adviser.py', 'advice_cli.py'):
                shutil.copy(HERE / name, plugin)

            def invoke(script, payload=None):
                return json.loads(subprocess.check_output(
                    [sys.executable, '-B', str(script)], cwd=tmp, timeout=10,
                    input=json.dumps(payload).encode()))

            brief = invoke(gate)
            self.assertEqual(brief['planning'], {'contract': 1, 'command': 'runway-advise'})
            self.assertFalse(brief['wakeAgent'])
            example = json.loads((HERE / 'advice.example.json').read_text())
            cli = plugin / 'advice_cli.py'
            for changes, expected in [({}, 'consider-blocked'), ({'hold': 'human'}, 'defer'),
                                      ({'inventory': 'incomplete'}, 'reconcile')]:
                self.assertEqual(invoke(cli, example | changes)['plannerDecision'], expected)
            self.assertIsNone(invoke(cli))
            self.assertEqual(json.loads(path.read_text()), snapshot)
            path.unlink()
            self.assertNotIn('planning', invoke(gate))
            path.write_text(json.dumps(snapshot))
            (plugin / gate.name).unlink()
            self.assertNotIn('planning', invoke(gate))
