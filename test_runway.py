import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import runway as r


class Tests(unittest.TestCase):
    def test_planner_gate(self):
        from staff_runway_brief import brief

        self.assertTrue(brief(self.root, 1)["wakeAgent"])
        r.save(self.root / "last.json", {"checked": 100, "wakeAgent": False})
        self.assertFalse(brief(self.root, 459)["wakeAgent"])
        self.assertTrue(brief(self.root, 460)["wakeAgent"])
        self.assertTrue(brief(self.root, 99)["wakeAgent"])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cfg = {"staff": ["dev"], "coordinator": "lead", "target": 2, "boards": {}}
        for name in ["one", "two"]:
            path = self.root / (name + ".db")
            self.cfg["boards"][name] = {
                "db": str(path),
                "project": "p",
                "workspace": str(self.root),
                "release": name == "one",
            }
            db = sqlite3.connect(path)
            self.addCleanup(db.close)
            setattr(self, name, db)
            db.executescript("""CREATE TABLE tasks(id text primary key, status,assignee,project_id default 'p', workspace_path,workspace_kind default 'dir',created_by default 'lead',title default 'private',body default 'private',started_at,completed_at,max_runtime_seconds default 900);
            CREATE TABLE task_links(parent_id,child_id);CREATE TABLE task_events(id integer primary key,task_id,kind);""")

    def add(self, id, status, db=None, owner="dev"):
        db = db or self.one
        db.execute(
            "insert into tasks(id,status,assignee,workspace_path) values(?,?,?,?)",
            (id, status, owner, str(self.root)),
        )
        db.commit()

    def report(self):
        return r.report(self.cfg, self.root, 1000)

    def test_ready_not_working(self):
        self.add("a", "ready")
        self.assertEqual(self.report()["staff"]["dev"]["status"], "queued")
        self.add("b", "ready", self.two)
        self.assertEqual(self.report()["staff"]["dev"]["status"], "collision-risk")

    def test_held(self):
        self.add("a", "blocked")
        self.add("b", "todo")
        self.one.execute("insert into task_links values('a','b')")
        self.one.commit()
        self.assertEqual(self.report()["staff"]["dev"]["next"], 0)

    def test_owner_missing(self):
        self.add("a", "blocked", owner=None)
        self.assertEqual(self.report()["unowned"], 1)

    def test_conflict(self):
        for db in (self.one, self.two):
            self.add("a", "running", db)
        self.assertEqual(self.report()["staff"]["dev"]["status"], "conflict")

    def test_chain(self):
        self.add("a", "running")
        self.add("b", "todo")
        self.add("c", "todo")
        self.add("d", "todo")
        self.one.executescript(
            "insert into task_links values ('a','b'),('b','c'),('missing','d');"
        )
        self.assertFalse(self.report()["wakeAgent"])
        self.assertEqual(self.report()["staff"]["dev"]["next"], 2)

    def test_repeated_deficit(self):
        for t in (1000, 1020, 2000):
            msg = r.tick(self.cfg, self.root, t)
            self.assertTrue(msg["wakeAgent"])
            self.assertNotIn("private", json.dumps(msg))
        self.assertIn("dev", msg["overdue"])

    def test_unknown(self):
        Path(self.cfg["boards"]["two"]["db"]).unlink()
        with self.assertRaises(sqlite3.Error):
            self.report()

    def test_observe_only(self):
        self.add("t_aaaaaaaa", "blocked", self.two)
        with self.assertRaises(ValueError):
            r.reserve(self.cfg, self.root, "two", "t_aaaaaaaa")

    def stage(self):
        self.add("t_aaaaaaaa", "blocked")
        self.one.executescript(
            "update tasks set title='[runway] private'; insert into task_events(task_id,kind) values('t_aaaaaaaa','created'),('t_aaaaaaaa','blocked');"
        )
        r.reserve(self.cfg, self.root, "one", "t_aaaaaaaa")

    def test_later_hold(self):
        self.stage()
        self.one.executescript(
            "insert into task_events(task_id,kind) values('t_aaaaaaaa','commented');"
        )
        with patch.object(r, "release") as send:
            self.assertEqual(r.tick(self.cfg, self.root, 10)["invalid"], 1)
            send.assert_not_called()

    def test_handoff(self):
        self.stage()
        self.add("x", "running", self.two)
        with patch.object(r, "release") as send:
            r.tick(self.cfg, self.root, 10)
            send.assert_not_called()
            self.two.executescript("update tasks set status='done';")
            send.side_effect = lambda *_: self.one.executescript(
                "update tasks set status='ready';"
            )
            self.assertEqual(
                r.tick(self.cfg, self.root, 15)["staff"]["dev"]["status"], "queued"
            )
            self.one.executescript("update tasks set status='running';")
            self.assertEqual(
                r.tick(self.cfg, self.root, 20)["staff"]["dev"]["status"], "low"
            )
            send.assert_called_once()

    def test_ready_blocks_release(self):
        self.stage()
        self.add("x", "ready", self.two)
        with patch.object(r, "release") as send:
            r.tick(self.cfg, self.root, 10)
            send.assert_not_called()

    def test_stale_body(self):
        self.stage()
        self.one.executescript("update tasks set body='revised';")
        self.assertEqual(self.report()["invalid"], 1)

    def test_two_idle_people_one_dispatch_each(self):
        self.stage()
        self.cfg["staff"].append("pm")
        for task in ["t_bbbbbbbb", "t_cccccccc"]:
            self.add(task, "blocked", owner="pm")
            self.one.execute(
                "update tasks set title='[runway] planned' where id=?", (task,)
            )
            self.one.executemany(
                "insert into task_events(task_id,kind) values(?,?)",
                [(task, "created"), (task, "blocked")],
            )
            self.one.commit()
            r.reserve(self.cfg, self.root, "one", task)

        def admit(cfg, pin):
            self.one.execute(
                "update tasks set status='ready' where id=?", (pin["task"],)
            )
            self.one.commit()

        with patch.object(r, "release", side_effect=admit) as send:
            data = r.tick(self.cfg, self.root, 100)
            self.assertEqual(send.call_count, 2)
            self.assertEqual(data["staff"]["pm"]["reserve"], 1)

    def test_no_false_success_after_noop(self):
        self.stage()
        with patch.object(r, "release"), self.assertRaises(RuntimeError):
            r.tick(self.cfg, self.root, 1)

    def test_transition_consumed_once(self):
        (self.root / "completion").touch()
        self.assertTrue(r.tick(self.cfg, self.root, 1)["transition"])
        self.assertFalse(r.tick(self.cfg, self.root, 2)["transition"])

    def test_planner_only_for_fresh_work_and_free_pm(self):
        self.cfg["staff"].append("pm")
        self.cfg["planner"] = "pm"
        self.cfg["boards"]["one"]["planning"] = "Scope approved"
        self.add("old", "done")
        self.one.executescript("update tasks set completed_at=100 where id='old';")
        self.add("busy", "running", self.two, "pm")
        with patch.object(r, "plan") as call:
            r.tick(self.cfg, self.root, 200)
            call.assert_not_called()
            self.two.executescript("update tasks set status='done';")
            r.tick(self.cfg, self.root, 201)
            call.assert_called_once()
            r.tick(self.cfg, self.root, 202)
            r.tick(self.cfg, self.root, 15000)
            call.assert_called_once()
            self.one.executescript("update tasks set completed_at=16000;")
            r.tick(self.cfg, self.root, 16001)
            self.assertEqual(call.call_count, 2)

    def test_planner_never_writes_on_observer_board(self):
        self.cfg["staff"].append("pm")
        self.cfg["planner"] = "pm"
        self.cfg["boards"]["two"]["planning"] = "No permission"
        self.add("old", "done", self.two)
        self.two.executescript("update tasks set completed_at=100;")
        with patch.object(r, "plan") as call:
            r.tick(self.cfg, self.root, 200)
            call.assert_not_called()
