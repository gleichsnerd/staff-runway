"""Independent pre-agent gate. Never releases work or runs a board command."""

import json
import runpy
import time
from pathlib import Path


def brief(root, now):
    try:
        snapshot = json.loads((root / "last.json").read_text())
        if not 0 <= now - snapshot["checked"] < 360:
            raise ValueError("stale")
        if type(snapshot["wakeAgent"]) is not bool:
            raise ValueError("invalid")
        snapshot.pop("planning", None)
        return snapshot
    except (KeyError, ValueError, TypeError, OSError):
        return {"wakeAgent": True, "fault": "controller-stale-or-unavailable"}


def planning_brief(root, now):
    report = brief(root, now)
    if "fault" not in report:
        report["planning"] = {"contract": 1, "command": "runway-advise"}
    return report


if __name__ == "__main__":
    script = Path(__file__).resolve()
    home = script.parents[1]
    if script.parent.name == "staff-runway" and home.name == "plugins":
        home = home.parent
    source = home / "plugins" / "staff-runway" / script.name
    try:
        provider = runpy.run_path(str(source))["planning_brief"]
        report = provider(home / "staff-runway", time.time())
    except (OSError, ImportError, SyntaxError, KeyError, TypeError, ValueError):
        report = brief(home / "staff-runway", time.time())
    print(json.dumps(report, sort_keys=True))
