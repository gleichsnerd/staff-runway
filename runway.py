"""Shared-team runway. POSIX, Python 3.10+, no third-party dependencies."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing, contextmanager
from pathlib import Path


def home():
    return Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes")) / "staff-runway"


def load(root):
    cfg = json.loads((root / "config.json").read_text())
    if not cfg["boards"] or not cfg["staff"] or not 1 <= cfg["target"] <= 10:
        raise ValueError("Invalid roster or target")
    for key in [*cfg["boards"], *cfg["staff"], cfg["coordinator"]]:
        if not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]*", key):
            raise ValueError("Invalid name")
    if len({Path(b["db"]).resolve() for b in cfg["boards"].values()}) != len(
        cfg["boards"]
    ):
        raise ValueError("Duplicate board")
    return cfg


@contextmanager
def locked(root):
    with (root / "lock").open("a") as fp:
        fcntl.flock(fp, fcntl.LOCK_EX)
        yield


def save(path, data):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as fp:
        json.dump(data, fp, sort_keys=True)
        fp.flush()
        os.fsync(fp.fileno())
    os.replace(fp.name, path)


def read(path):
    return json.loads(path.read_text()) if path.exists() else {}


def connect(spec):
    return sqlite3.connect(Path(spec["db"]).as_uri() + "?mode=ro", uri=True, timeout=2)


def snapshot(cfg):
    jobs = {}
    edges = {}
    missing = 0
    for board, spec in cfg["boards"].items():
        with closing(connect(spec)) as db:
            db.execute("BEGIN")
            for task, status, owner in db.execute(
                "SELECT id,status,assignee FROM tasks WHERE status NOT IN ('done','archived')"
            ):
                if not owner:
                    missing += 1
                jobs[board, task] = (status, owner)
            for child, parent in db.execute(
                "SELECT l.child_id,l.parent_id FROM task_links l LEFT JOIN tasks p ON p.id=l.parent_id WHERE p.status IS NOT 'done'"
            ):
                edges.setdefault((board, child), set()).add((board, parent))
    return jobs, edges, missing


def fingerprint(cfg, board, task):
    spec = cfg["boards"][board]
    if spec.get("release") is not True or not re.fullmatch("t_[a-f0-9]{8,64}", task):
        raise ValueError("Not eligible")
    with closing(connect(spec)) as db:
        db.execute("BEGIN")
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT * FROM tasks WHERE id=?", (task,)).fetchone()
        events = [
            tuple(e)
            for e in db.execute(
                "SELECT id,kind FROM task_events WHERE task_id=? ORDER BY id", (task,)
            )
        ]
        links = [
            tuple(e)
            for e in db.execute(
                "SELECT parent_id,child_id FROM task_links WHERE child_id=? OR parent_id=? ORDER BY 1,2",
                (task, task),
            )
        ]
        if (
            not row
            or row["status"] != "blocked"
            or row["created_by"] != cfg["coordinator"]
            or row["started_at"] is not None
            or not row["title"].startswith("[runway] ")
            or not row["body"]
            or row["assignee"] not in cfg["staff"]
        ):
            raise ValueError("Not a fresh coordinator reserve")
        if (
            not spec["project"]
            or row["project_id"] != spec["project"]
            or row["workspace_kind"] != "dir"
            or row["workspace_path"] != spec["workspace"]
            or not Path(spec["workspace"]).is_dir()
            or not 0 < (row["max_runtime_seconds"] or 0) <= 7200
        ):
            raise ValueError("Project, workspace or runtime mismatch")
        if [e[1] for e in events] != ["created", "blocked"] or any(
            child == task for _, child in links
        ):
            raise ValueError("Not an untouched staged root")
        digest = hashlib.sha256(
            json.dumps([dict(row), events, links], sort_keys=True).encode()
        ).hexdigest()
        return {
            "board": board,
            "task": task,
            "owner": row["assignee"],
            "digest": digest,
        }


def reserve(cfg, root, board, task):
    with locked(root):
        pin = fingerprint(cfg, board, task)
        path = root / "reserves.json"
        pool = read(path)
        key = board + ":" + task
        if key in pool and pool[key] != pin:
            raise ValueError("Changed reserve")
        pool[key] = pin
        save(path, pool)


def assess(cfg, root):
    """Compute coverage across boards without releasing any work."""
    jobs, edges, missing = snapshot(cfg)
    available = []
    invalid = 0
    for pin in read(root / "reserves.json").values():
        board, task = pin["board"], pin["task"]
        if jobs.get((board, task), (None,))[0] in ("ready", "running"):
            continue
        try:
            if pin != fingerprint(cfg, board, task):
                raise ValueError("Changed")
        except (KeyError, ValueError):
            invalid += 1
            continue
        available.append(pin)
    staff = {}
    for owner in cfg["staff"]:
        work = {k: v[0] for k, v in jobs.items() if v[1] == owner}
        runs = {k for k, v in work.items() if v == "running"}
        ready = {k for k, v in work.items() if v == "ready" and not edges.get(k)}
        # Only count a serial chain. External parents and fan-out aren't guaranteed runway.
        cursor = runs or ready
        depth = 0
        fork = False
        while len(cursor) == 1 and depth < cfg["target"]:
            children = {
                k for k, v in work.items() if v == "todo" and edges.get(k) == cursor
            }
            if len(children) > 1:
                fork = True
                break
            if not children:
                break
            depth += 1
            cursor = children
        bank = sum(p["owner"] == owner for p in available)
        nxt = depth + bank
        if len(runs) > 1:
            state = "conflict"
        elif len(ready) > 1 or (runs and ready) or fork:
            state = "collision-risk"
        elif not runs:
            state = "queued" if ready else "idle"
        else:
            state = "covered" if nxt >= cfg["target"] else "low"
        staff[owner] = {
            "status": state,
            "running": len(runs),
            "ready": len(ready),
            "next": nxt,
            "reserve": bank,
        }
    gap = missing or invalid or any(s["status"] != "covered" for s in staff.values())
    summary = {
        "wakeAgent": bool(gap),
        "staff": staff,
        "unowned": missing,
        "invalid": invalid,
    }
    return summary, available


def report(cfg, root, now=None):
    return assess(cfg, root)[0]


def release(cfg, pin):
    subprocess.run(
        [
            cfg["cli"],
            "-p",
            cfg["coordinator"],
            "kanban",
            "--board",
            pin["board"],
            "unblock",
            pin["task"],
            "--reason",
            "Runway: approved reserve, owner free",
        ],
        check=True,
        timeout=35,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def plan(cfg, root, board, stamp):
    """Only create the fixed read-only planning brief, never execute its proposals."""
    spec = cfg["boards"][board]
    title = "[runway] Plan the next approved handoffs · " + str(int(stamp))
    body = (
        "Read the workspace rules. Planning only for this board. "
        + spec["planning"]
        + " Inspect recent outcomes and open dependencies. Return up to two useful, nonduplicate "
        "next assignments per eligible role with prerequisite IDs, paths, evidence, reviewer and "
        "scope source. Report constraints and decision owner instead of filler. Private handoff "
        "only. No file edits, board management, execution of proposals, commits, publishing, "
        "hardware, live records, services or external calls. No public update."
    )
    cmd = [
        cfg["cli"],
        "-p",
        cfg["coordinator"],
        "kanban",
        "--board",
        board,
        "create",
        title,
        "--project",
        spec["project"],
        "--workspace",
        "dir:" + spec["workspace"],
        "--initial-status",
        "blocked",
        "--assignee",
        cfg["planner"],
        "--priority",
        "40",
        "--created-by",
        cfg["coordinator"],
        "--idempotency-key",
        "runway-plan-" + board + "-" + str(int(stamp)),
        "--max-runtime",
        "30m",
        "--body",
        body,
        "--json",
    ]
    task = json.loads(
        subprocess.check_output(cmd, timeout=45, stderr=subprocess.DEVNULL)
    )["id"]
    with closing(connect(spec)) as db:
        if db.execute(
            "SELECT title,body,assignee FROM tasks WHERE id=?", (task,)
        ).fetchone() != (title, body, cfg["planner"]):
            raise ValueError("Plan mismatch")
    pin = fingerprint(cfg, board, task)
    path = root / "reserves.json"
    pins = read(path)
    pins[board + ":" + task] = pin
    save(path, pins)


def request_plan(cfg, root, data, now):
    pm = cfg.get("planner")
    if not pm or data["invalid"] or data["unowned"]:
        return
    planner = data["staff"][pm]
    if planner["status"] != "idle" or planner["reserve"]:
        return
    if not any(
        v["status"] in ("idle", "low") and not v["reserve"]
        for o, v in data["staff"].items()
        if o != pm
    ):
        return
    path = root / "planning.json"
    ledger = read(path)
    choices = []
    for board, spec in cfg["boards"].items():
        if spec.get("release") is not True or not spec.get("planning"):
            continue
        with closing(connect(spec)) as db:
            if db.execute(
                "SELECT 1 FROM tasks WHERE title LIKE '[runway] Plan the next approved handoffs%' AND status NOT IN ('done','archived')"
            ).fetchone():
                continue
            stamp = db.execute(
                "SELECT max(completed_at) FROM tasks WHERE status='done' AND project_id=? AND assignee NOT IN (?,?)",
                (spec["project"], pm, cfg["coordinator"]),
            ).fetchone()[0]
        prev = ledger.get(board)
        if not stamp or not 0 <= now - stamp < 86400:
            continue
        if prev and (
            stamp <= prev["stamp"] or now - prev["at"] < cfg.get("plan_cooldown", 7200)
        ):
            continue
        choices.append((prev["at"] if prev else 0, board, stamp))
    if choices:
        _, board, stamp = min(choices)
        plan(cfg, root, board, stamp)
        ledger[board] = {"stamp": stamp, "at": now}
        save(path, ledger)


def tick(cfg, root, now):
    """Run one live planning and admission cycle under the coordinator lock."""
    with locked(root):
        request_plan(cfg, root, report(cfg, root), now)
        data, pool = assess(cfg, root)
        event = root / "completion"
        observed = event.stat().st_mtime_ns if event.exists() else 0
        # Bound CLI latency. Recheck portfolio and pin immediately before admission.
        admitted = set()
        deadline = time.monotonic() + 75
        for pin in pool:
            if time.monotonic() >= deadline:
                break
            if pin["owner"] in admitted:
                continue
            if data["staff"][pin["owner"]]["status"] != "idle":
                continue
            fresh, valid = assess(cfg, root)
            if pin not in valid or fresh["staff"][pin["owner"]]["status"] != "idle":
                continue
            release(cfg, pin)
            key = pin["board"], pin["task"]
            with closing(connect(cfg["boards"][key[0]])) as db:
                row = db.execute(
                    "SELECT status,assignee FROM tasks WHERE id=?", (key[1],)
                ).fetchone()
            if (
                not row
                or row[0] not in ("ready", "running", "done")
                or row[1] != pin["owner"]
            ):
                raise RuntimeError("Admission not confirmed")
            path = root / "reserves.json"
            pins = read(path)
            pins.pop(":".join(key))
            save(path, pins)
            admitted.add(pin["owner"])
            data = report(cfg, root)
        path = root / "gaps.json"
        prev = read(path)
        current = {}
        for owner, item in data["staff"].items():
            if item["status"] == "covered":
                continue
            old = prev.get(owner, {})
            start = old.get("since", now) if old.get("state") == item["status"] else now
            current[owner] = {"since": min(start, now), "state": item["status"]}
        save(path, current)
        data["overdue"] = [
            o
            for o, v in current.items()
            if now - v["since"] >= cfg.get("escalate_seconds", 600)
        ]
        last = root / "last.json"
        data["transition"] = observed > read(last).get("observed", 0)
        save(last, dict(data, checked=now, observed=observed))
        return data


def args(parser):
    parser.add_argument(
        "operation", choices=["status", "tick", "reserve"], nargs="?", default="status"
    )
    parser.add_argument("board", nargs="?")
    parser.add_argument("task", nargs="?")


def run(ns):
    root = home()
    cfg = load(root)
    if ns.operation == "reserve":
        reserve(cfg, root, ns.board, ns.task)
    result = (
        tick(cfg, root, int(time.time()))
        if ns.operation == "tick"
        else report(cfg, root)
    )
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    args(parser)
    run(parser.parse_args())
