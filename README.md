# Runway

**One team, multiple Kanban boards.** Runway helps [Hermes Agent](https://hermes-agent.nousresearch.com/docs) coordinate shared workers across projects.

Say two projects need the same reviewer. Runway keeps the second review on hold while the first is in progress. Once the reviewer is free, Runway can release the preapproved task, unless another assignment is already waiting. Hermes handles dispatch.

[Setup](OPERATIONS.md#install) · [Automatic handoffs](OPERATIONS.md#enroll-one-task) · [Troubleshooting](OPERATIONS.md#troubleshooting) · [MIT license](LICENSE)

## Try it without a live board

The tests run locally with Python 3.10+, SQLite and POSIX file locks. No model or third-party Python packages required.

```bash
git clone --branch v1.1.0-rc.4 https://github.com/gleichsnerd/runway.git
cd runway
python3 -B -m unittest -q
python3 -B upgrade_doctor.py < upgrade.example.json
```

## Check your team

After [setup](OPERATIONS.md#install), run this read-only command with your coordinator profile:

```bash
hermes -p lead runway status
```

Look for workers with competing assignments, tasks without owners and queues about to run dry. `ready` means waiting for dispatch. `running` means claimed, not proof that the worker started.

**Existing installs:** The repository is now `runway`. The plugin ID and configuration directory remain `staff-runway`.

**v1.1.0-rc.4 prerelease:** [Upgrade Doctor and planner integration](UPGRADE_DOCTOR.md) check selected instructions and provide planning decisions without editing policy or creating tasks. The example checks synthetic input only.
