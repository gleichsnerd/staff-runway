# Operator guide

## Install

These instructions cover `v1.1.0-rc.4`. Start in the [Runway checkout](README.md#try-it-without-a-live-board) with Hermes Agent, Kanban and plugin CLI support. Choose **one** coordinator. This example uses an existing named profile `lead` and the standard profile layout. Adjust both variables for your machine. Use a fresh plugin directory. Back up existing installations rather than copying over them. Run the [upgrade preflight](UPGRADE_DOCTOR.md) before promotion.

```bash
PROFILE=lead
ROOT="$HOME/.hermes/profiles/$PROFILE"
umask 077
mkdir -p "$ROOT/plugins/staff-runway" "$ROOT/staff-runway" "$ROOT/scripts"
cp -n plugin.yaml __init__.py runway.py adviser.py advice_cli.py upgrade_doctor.py staff_runway_brief.py "$ROOT/plugins/staff-runway/"
cp -n ADVICE.md UPGRADE_DOCTOR.md advice.example.json upgrade.example.json "$ROOT/plugins/staff-runway/"
cp -n staff_runway_tick.py staff_runway_brief.py "$ROOT/scripts/"
cp -n config.example.json "$ROOT/staff-runway/config.json"
hermes -p "$PROFILE" plugins doctor --ci "$ROOT/plugins/staff-runway"
hermes -p "$PROFILE" plugins enable staff-runway --no-allow-tool-override
hermes -p "$PROFILE" kanban boards list
```

Edit `$ROOT/staff-runway/config.json` before continuing. Replace every example path and identifier. Use absolute paths, not `~`. Keep `release` false while checking your setup.

| Setting | Meaning |
| --- | --- |
| `coordinator`, `cli` | Profile slug and absolute path from `command -v hermes` |
| `staff` | Worker profile slugs shared across the boards |
| `target` | Successors per worker, excluding the current task (1–10) |
| `escalate_seconds` | Time in the same uncovered state before the role appears in `overdue` |
| `boards` | Map board slugs to distinct Kanban database paths, project IDs, exact workspace directories and release permissions |

Run `hermes -p "$PROFILE" runway status` for a read-only check. Look for `unowned` tasks and `invalid` reserves. Under `staff`, `running` means claimed, `ready` means waiting for dispatch, and `next` counts a single unambiguous chain of same-owner successors plus valid reserves. A fork or competing assignments can produce `collision-risk`; concurrent claims produce `conflict`. A gap requests attention via `wakeAgent`; it does not prove an agent ran.

Store configuration, scripts and state outside the checkout. Restrict write access to the coordinator. Treat configuration and workspaces as trusted inputs. The example coordinator prompt is advisory, not a permissions sandbox. Optional agent jobs use your Hermes provider and may send context to it. Skip them for local-only operation.

## Enroll one task

First confirm `hermes -p "$PROFILE" runway status` matches the board. Set `release: true` only on a trusted board where the coordinator is authorized to release work. Choose an idle worker and a real approved task. Substitute your values below. Do not stage an existing hold.

```bash
hermes -p "$PROFILE" kanban --board example create '[runway] Review the draft' \
  --assignee reviewer --created-by "$PROFILE" --project p_example \
  --workspace dir:/home/example/projects/example --initial-status blocked \
  --body 'Read the approved draft and return review notes only.' \
  --max-runtime 30m --idempotency-key review-example-01
```

Attach any review children before enrollment. Set `TASK` to the returned ID and verify the card before running the last two commands.

```bash
hermes -p "$PROFILE" kanban --board example show "$TASK" --json
hermes -p "$PROFILE" runway reserve example "$TASK"
hermes -p "$PROFILE" runway status
```

## What qualifies

Only the coordinator may opt an approved board into `release: true`. Use a trusted profile and an isolated board with trusted operators. Create a new `[runway] ` root using `hermes kanban --board SLUG create` with `--initial-status blocked`, explicit `--created-by` coordinator slug, assignee, project, dir workspace, nonempty acceptance body, idempotency key and bounded runtime (at most 2h). Attach any independent downstream checks before enrollment. Verify all fields, absence of parents, disjoint output paths and approvals. Never tag human holds. Run `hermes runway reserve SLUG TASK_ID` to pin the exact staged root and its links and event history. Only an untouched created/blocked root qualifies. Titles alone never authorize anything. A subsequent comment, changed content or new dependency invalidates it. To withdraw, pause scheduling, remove the private pin from reserves.json and verify the board before resuming. Never edit Kanban SQLite.

`hermes runway tick` is a **live** admission, not a preview. A private coordinator lock serializes ticks. It checks all boards again, releases at most one eligible reserve per free owner per invocation via the Hermes CLI, and reads back the owner and state. After 75 seconds remaining admissions wait for the next tick. Normal Hermes dispatch still controls startup. No cross-board transaction exists: an independent writer can race the check; this plugin detects but does not kill overlapping workers. Do not schedule other allocators for the same roster. Existing ready work blocks reserve release. Unowned work, conflicts, invalid reservations, idle roles, insufficient serial successors and missing pickup all request attention. A target of two means two beyond the current card. Scheduled, held and external prerequisites don't count. Branches are treated conservatively.

## Schedule

For local-only scheduling use just the first command. Check the Python path before scheduling. The second command adds an optional agent job with a **pre-run script**, not a change monitor. A planning run must not monopolize the controller's scheduler claim. Customize `coordinator.txt` with local boundaries. For new jobs only, in Bash:

```sh
hermes -p "$PROFILE" cron create 'every 2m' --name 'Runway controller' --script staff_runway_tick.py --no-agent --interpreter /usr/bin/python3 --workdir "$ROOT/staff-runway" --deliver local --catch-up off
hermes -p "$PROFILE" cron create 'every 5m' "$(<coordinator.txt)" --name 'Runway planning' --script staff_runway_brief.py --interpreter /usr/bin/python3 --workdir "$ROOT" --deliver inbox --no-wrap-response
```

For an existing planning job pause, then edit the same ID using `--monitor-script '' --agent --script staff_runway_brief.py --interpreter /usr/bin/python3 --prompt "$(<coordinator.txt)"`, resume, and verify schedule, destination, runs and board pickup. Use a stable interpreter. Both scripts use their location to resolve the profile. Native completion and block observers mark transitions where Hermes loads those hooks. The next tick reconciles the live graph even without a marker. This is not synchronous dispatch. Only healthy runs emit wakeAgent=false. Gaps persist across restarts in gaps.json; last.json records role-only counts, overdue roles, and the tick. An agent handles judgment, not queue eligibility. A missing or six-minute-old report wakes the coordinator. If the agent cannot plan work, it must record a constraint; it cannot be guaranteed to create meaningful work.

## Optional PM planning

Set top-level `planner` to a roster slug and add a `planning` scope string on each permitted release-enabled board. With an idle planner and an uncovered specialist, the coordinator can issue one fixed read-only planning task for new non-PM, non-coordinator completions from the last day. Only the least recently served eligible board is selected per pass. An open planning task prevents a repeat on that board. The default `plan_cooldown` is 7200 seconds per board. Proposals never authorize implementation. Disable by removing `planner`. Verify the workspace rules and scope before enabling. The scheduler can request plans and release reviewed reserves, not guarantee a source of new useful work.

## Troubleshooting

- **Idle with a reserve:** Check `invalid`, the project and workspace, worker queue, last tick and any post-approval edits. A title is not authorization.
- **Ready but not running:** Check Hermes dispatch and worker capacity. Do not release a second assignment.
- **Stale report:** Check controller cron runs, interpreter, file permissions and database paths. The brief requests attention if `last.json` is missing or at least six minutes old. A successful scheduler exit alone is not proof of a fresh report.
- **Privacy:** Keep `config.json`, `last.json`, `gaps.json`, `planning.json`, `reserves.json`, `lock` and `completion` local. The report includes staff slugs. Do not post reports publicly.

## Rollback

Pause both jobs first (disabling native hooks alone will not stop scripts). Restore prior job settings or keep them paused, then disable the plugin. Existing assignments remain intact. No instance data or task contents are shipped in this package.

## Contributing

Run the [test command](README.md#try-it-without-a-live-board) and include a regression case for scheduling changes. Use synthetic board data only. Do not submit real board files, prompts, account details, task IDs or runtime reports. Check Kanban schema compatibility after Hermes upgrades.