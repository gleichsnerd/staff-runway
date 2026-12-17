"""Independent pre-agent gate. Never releases work or runs a board command."""

import json
import time
from pathlib import Path


def brief(root, now):
    try:
        snapshot = json.loads((root / "last.json").read_text())
        if not 0 <= now - snapshot["checked"] < 360:
            raise ValueError("stale")
        if type(snapshot["wakeAgent"]) is not bool:
            raise ValueError("invalid")
        return snapshot
    except (KeyError, ValueError, TypeError, OSError):
        return {"wakeAgent": True, "fault": "controller-stale-or-unavailable"}


if __name__ == "__main__":
    print(
        json.dumps(
            brief(Path(__file__).resolve().parents[1] / "staff-runway", time.time()),
            sort_keys=True,
        )
    )
