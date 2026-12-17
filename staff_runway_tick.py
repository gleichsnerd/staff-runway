"""Run as the owning coordinator's script-only controller."""

import json
import os
import sys
import time
from pathlib import Path

os.umask(0o077)
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "plugins/staff-runway"))
try:
    import runway

    state = root / "staff-runway"
    result = runway.tick(runway.load(state), state, int(time.time()))
except Exception as exc:  # noqa: BLE001 - only expose the fault type to the scheduler
    result = {"wakeAgent": True, "fault": type(exc).__name__}
print(json.dumps(result, sort_keys=True))
