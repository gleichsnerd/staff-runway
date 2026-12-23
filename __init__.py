"""Native Hermes entrypoint. Observers never change a Kanban board."""

# ruff: noqa: N999 -- Hermes loads this package by its hyphenated plugin slug.

from . import advice_cli, runway, upgrade_doctor


def completed(board=None, **_):
    root = runway.home()
    if (root / "config.json").is_file() and board in runway.load(root)["boards"]:
        (root / "completion").touch(mode=0o600)


def register(ctx):
    ctx.register_cli_command(
        "runway-upgrade-doctor",
        "Check a selected upgrade snapshot from stdin without changing policy",
        upgrade_doctor.setup,
        upgrade_doctor.run,
    )
    ctx.register_cli_command(
        "runway-advise",
        "Read one project snapshot from stdin and return advice only",
        advice_cli.setup,
        advice_cli.run,
    )
    ctx.register_cli_command(
        "runway",
        "Check shared staffing or authorize a new reserve",
        runway.args,
        runway.run,
    )
    ctx.register_hook("kanban_task_completed", completed)
    ctx.register_hook("kanban_task_blocked", completed)
