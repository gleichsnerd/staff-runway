# Staff Runway

**1.1.0-rc.3 prerelease:** Adds a stateless adviser for a single coordinator. It recommends the next step from one supplied snapshot. It does not collect conversations, create tasks, verify permissions or change scheduling. The existing staffing commands and their permissions are unchanged.

A local [Hermes Agent](https://hermes-agent.nousresearch.com/docs) plugin for teams that share workers across Kanban boards. It answers two questions: **Who is actually working? What can they pick up next?**

Suppose a reviewer is busy on one board and has a preapproved review waiting on another. Staff Runway holds the second review until the first finishes. If a different assignment is already ready, the reserve stays put. Hermes still dispatches the work.

## Try it read-only

Requires Python 3.10+, POSIX file locks, SQLite and a Hermes installation with Kanban and plugin CLI support. No third-party Python runtime packages. The controller runs locally without a model. Optional agent jobs use your Hermes provider and may send context to it. Skip them for local-only operation.

```bash
git clone --branch v1.1.0-rc.3 https://github.com/gleichsnerd/staff-runway.git
cd staff-runway
python3 -B -m unittest -v test_runway test_adviser test_advice_cli
python3 -B advice_cli.py < advice.example.json
```

The tests use temporary databases. They do not need a live board. For installation, choose **one** coordinator. The example assumes an existing named profile `lead` and the standard profile layout. Adjust both variables for your machine. Start with a fresh plugin directory; back up an existing installation instead of overwriting it.

```bash
PROFILE=lead
ROOT="$HOME/.hermes/profiles/$PROFILE"
umask 077
mkdir -p "$ROOT/plugins/staff-runway" "$ROOT/staff-runway" "$ROOT/scripts"
cp -n plugin.yaml __init__.py runway.py adviser.py advice_cli.py "$ROOT/plugins/staff-runway/"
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

```bash
hermes -p "$PROFILE" runway status
```

`status` reads the boards without changing them. Look for `unowned` tasks and `invalid` reserves. Under `staff`, `running` means claimed, `ready` means waiting for dispatch, and `next` counts a single unambiguous chain of same-owner successors plus valid reserves. A fork or competing assignments can produce `collision-risk`; concurrent claims produce `conflict`. A gap requests attention via `wakeAgent`; it does not prove an agent ran.

## Ask for planning advice

Run `hermes -p "$PROFILE" runway-advise < advice.example.json` with plugin CLI support, or use the standalone command above. The example returns `propose` with reason `blocked-proposal-only`. [Input and recovery rules](ADVICE.md) explain how to use the result. Keep snapshots local. A successful exit means the input was processed, not that any work was approved.

## Enable automatic handoffs

Read the [operator guide](OPERATIONS.md) before enabling releases. `reserve` records approval locally. **`tick` is live**, not a dry run. The plugin reads Kanban databases in read-only mode and uses Hermes CLI commands for board changes. There is no cross-board transaction: another scheduler can race a release. Never run competing allocators for the same roster.

## Contributing

Run the test command above and include a regression case for changes to scheduling. Use synthetic board data only. Do not submit real board files, prompts, account details, task IDs or runtime reports. The plugin relies on the Hermes Kanban schema; check compatibility after Hermes upgrades.

[MIT license](LICENSE)
