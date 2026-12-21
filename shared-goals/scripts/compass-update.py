"""Interactive Compass updater with Rich UI.

This script updates Compass.md with platform Shared Goals data and can optionally
create commit records for completed checklist items.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from daily_compass_shared import load_env_file
from shared_goals_platform import (
    create_contract,
    fetch_platform_shared_goals,
    sync_compass_tasks,
    update_compass_markdown,
)

try:  # pragma: no cover - graceful fallback when rich is absent
    from rich.console import Console
    from rich.prompt import Confirm, IntPrompt, Prompt
    from rich.table import Table
except Exception:  # noqa: BLE001
    # when rich is absent: an unusable rich (import error, or a broken install
    # raising on import) leaves the plain input()/print() UI in place.
    Console = None
    Confirm = None
    IntPrompt = None
    Prompt = None
    Table = None


def _default_compass_path() -> Path:
    """Compass.md inside the private vault.

    Read from the environment only, after the workplace .env was loaded:
    `sg` passes no path, the vault is the one the env file names. An unset
    vault falls back to $HOME, which keeps the script usable on a machine
    that was never onboarded.
    """
    obsidian_root = Path.home()
    env_vault = os.environ.get("OBSIDIAN_VAULT_PATH", "").strip()
    if env_vault:
        obsidian_root = Path(env_vault).expanduser()
    return obsidian_root / "Compass.md"


def _resolve_compass_path(path_arg: str) -> Path:
    candidate = Path(path_arg).expanduser()
    if candidate.exists() or candidate.parent.exists():
        return candidate
    return Path.home() / "Compass.md"


class RichUI:
    """UI adapter for the sync core: Rich rendering when available, plain otherwise.

    Owns the interactive prompting for compass-update: the sync loop itself lives
    in shared_goals_platform.sync_compass_tasks.
    """

    def __init__(self, console: Console | None) -> None:
        self.console = console

    def choice(self, prompt: str, allowed: list[str]) -> str:
        """Ask for one value out of `allowed`; blank answers keep asking.

        Used by `join` for the values the operator did not pass on the
        command line, so the request is complete before anything is sent.
        """
        hint = " | ".join(allowed)
        while True:
            if Prompt is not None:
                assert self.console is not None
                raw = Prompt.ask(f"{prompt} ({hint})", default="", console=self.console)
            else:
                raw = input(f"{prompt} ({hint}): ")
            value = str(raw or "").strip().lower()
            if value in allowed:
                return value
            if self.console:
                self.console.print(f"[yellow]Please choose one of: {hint}[/yellow]")
            else:
                print(f"Please choose one of: {hint}")

    def yes_no(self, prompt: str, default: bool = True) -> bool:
        if Confirm is not None:
            assert self.console is not None
            return Confirm.ask(prompt, default=default, console=self.console)
        suffix = "[Y/n]" if default else "[y/N]"
        raw = input(f"{prompt} {suffix} ").strip().lower()
        if not raw:
            return default
        return raw in {"y", "yes"}

    def optional_minutes(
        self, goal_title: str, *, default: int | None = None
    ) -> int | None:
        """Ask for minutes. A blank answer means `default` (None => skip).

        Callers pick the blank semantics: the report flow passes None (skip),
        the planning flow passes 1 (a plan is worth one minute).
        """
        hint = "(blank to skip)" if default is None else f"(blank = {default})"
        if IntPrompt is not None:
            assert self.console is not None
            raw = Prompt.ask(
                f"Minutes for '{goal_title}' {hint}", default="", console=self.console
            )
            raw = raw.strip()
            if not raw:
                return default
            try:
                value = int(raw)
            except ValueError:
                if self.console:
                    self.console.print(
                        "[yellow]Please enter a whole number or leave blank.[/yellow]"
                    )
                return default
            return max(0, value)

        while True:
            raw = input(f"Minutes for '{goal_title}' {hint}: ").strip()
            if not raw:
                return default
            try:
                value = int(raw)
            except ValueError:
                print("Please enter a whole number or leave blank.")
                continue
            if value < 0:
                print("Minutes must be non-negative.")
                continue
            return value

    def happy_moment(self, goal_title: str) -> str | None:
        if Prompt is not None:
            assert self.console is not None
            raw = Prompt.ask(
                f"Happy moment for '{goal_title}' (blank if none)",
                default="",
                console=self.console,
            ).strip()
            return raw or None
        raw = input(f"Happy moment for '{goal_title}' (blank if none): ").strip()
        return raw or None

    def commit_field_preview(
        self,
        goal_title: str,
        *,
        done: str,
        next_step: str | None,
    ) -> tuple[str, str | None]:
        if self.console and Table is not None:
            table = Table(title=f"Commit Preview: {goal_title}")
            table.add_column("Field", style="cyan", no_wrap=True)
            table.add_column("Value", style="white")
            table.add_row("done", done or "(empty)")
            table.add_row("next_step", next_step or "(none)")
            self.console.print(table)
        else:
            print("-" * 60)
            print(f"Commit preview for '{goal_title}':")
            print("-" * 60)
            print("done:")
            print((done or "(empty)").strip())
            print()
            print("next step:")
            print((next_step or "(none)").strip())
            print("-" * 60)

        if self.yes_no("Edit done value?", default=False):
            if Prompt is not None:
                assert self.console is not None
                raw = Prompt.ask(
                    "New done value", default=done, console=self.console
                ).strip()
            else:
                raw = input("New done value: ").strip()
            if raw:
                done = raw

        if self.yes_no("Edit next step value?", default=False):
            if Prompt is not None:
                assert self.console is not None
                raw = Prompt.ask(
                    "New next step value", default=next_step or "", console=self.console
                ).strip()
            else:
                raw = input("New next step value: ").strip()
            next_step = raw or None

        return done, next_step

    def note(self, message: str) -> None:
        if self.console:
            self.console.print(f"[yellow]{message}[/yellow]")
        else:
            print(message)

    def show_completed(
        self,
        goal_title: str,
        goal_tag: str,
        completed: list[str],
        incomplete: list[str],
    ) -> None:
        if self.console and Table is not None:
            table = Table(title=f"Completed Tasks: {goal_title} {goal_tag}")
            table.add_column("Done")
            for item in completed:
                table.add_row(item)
            self.console.print(table)
            return
        print()
        print(f"Completed tasks for {goal_title} {goal_tag}:")
        for item in completed:
            print(f"- {item}")


JOIN_DIMENSIONS = ["faith", "will", "feeling", "mind"]
JOIN_CADENCES = ["daily", "weekly", "monthly", "occasionally"]
JOIN_DIMENSION_HINT = " | ".join(JOIN_DIMENSIONS)
JOIN_CADENCE_HINT = " | ".join(JOIN_CADENCES)


HELP_TEXT = """Commands:
  sg compass          Update Compass.md, then offer the Commits and the drafts
                      (`sg` alone runs this command)
  sg join <goal_id>   Join a goal with one Contract, then run the routine
  sg help             Show this list
Options of join: --dimension, --cadence, --time; a missing value is asked for."""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="sg", description="Interactive Shared Goals Compass updater"
    )
    parser.add_argument(
        "--compass-path",
        default=None,
        help="Compass markdown path (default: Compass.md in the vault named by the env file)",
    )
    parser.add_argument(
        "--env-file",
        default=None,
        help="Workplace .env with SHARED_GOALS_API_BASE_URL / SHARED_GOALS_AGENT_KEY_ID "
        "(loaded before fetching; without it the Hermes .env is the fallback)",
    )
    parser.add_argument(
        "--no-sync-completed",
        action="store_true",
        help="Do not prompt for commit creation from completed tasks",
    )
    parser.add_argument(
        "command",
        nargs="?",
        choices=["compass", "join", "help"],
        default="compass",
        help="What to do: `compass` (the default, so `sg` alone runs it) writes "
        "Compass.md and offers the Commits; `join GOAL_ID` joins one goal with a "
        "Contract first, then runs the routine; `help` lists the commands",
    )
    parser.add_argument(
        "goal_id",
        nargs="?",
        default=None,
        help="The goal to join, after `join`",
    )
    parser.add_argument(
        "--dimension",
        default=None,
        help=f"Contract dimension for join ({JOIN_DIMENSION_HINT})",
    )
    parser.add_argument(
        "--cadence",
        default=None,
        help=f"Contract cadence for join ({JOIN_CADENCE_HINT})",
    )
    parser.add_argument(
        "--time",
        default=None,
        help="Contract time budget in minutes for join (integer, optional)",
    )
    args = parser.parse_args()
    if args.goal_id and args.command != "join":
        parser.error("a goal id follows `join` only")
    return args


def _collect_join_value(
    ui: RichUI, field: str, raw: str | None, allowed: list[str]
) -> str | None:
    """Resolve one join value: validate it, ask for it on a terminal, or fail.

    Returns None (after printing the allowed values) when the value is missing
    or invalid and the terminal cannot answer — nothing must be sent on a
    half-known request.
    """
    hint = " | ".join(allowed)
    value = str(raw or "").strip().lower()
    if value in allowed:
        return value
    if sys.stdin.isatty():
        return ui.choice(f"Contract {field}", allowed)
    print(f"join needs a {field}: {hint}", file=sys.stderr)
    return None


def _run_join(args: argparse.Namespace, ui: RichUI) -> bool:
    """Join the goal named after `join`; True on success.

    Every value is settled before the request is sent: on a terminal a missing
    dimension/cadence is asked for, outside one it is an error. A join is one
    Contract and nothing else — no Commit is created for it.
    """
    goal_id = str(args.goal_id or "").strip()
    dimension = _collect_join_value(ui, "dimension", args.dimension, JOIN_DIMENSIONS)
    if dimension is None:
        return False
    cadence = _collect_join_value(ui, "cadence", args.cadence, JOIN_CADENCES)
    if cadence is None:
        return False
    time_minutes: int | None = None
    raw_time = str(args.time or "").strip()
    if raw_time:
        try:
            time_minutes = max(0, int(raw_time))
        except ValueError:
            print(
                "--time must be an integer number of minutes (or omitted).",
                file=sys.stderr,
            )
            return False
    try:
        create_contract(
            goal_id, dimension=dimension, cadence=cadence, time_minutes=time_minutes
        )
    except RuntimeError as exc:
        print(f"Join failed: {exc}", file=sys.stderr)
        return False
    print(f"Joined {goal_id} ({dimension}, {cadence})")
    return True


def main() -> int:
    args = parse_args()
    console = Console() if Console is not None else None

    # The vault-side flow runs in shells without the workplace environment;
    # the platform fetch must see the workplace .env before it looks anywhere
    # else (fetch_platform's own fallback is the Hermes .env, which carries no
    # Shared Goals keys on a user's machine).
    if getattr(args, "env_file", None):
        load_env_file(Path(args.env_file).expanduser())

    # The join comes after the environment: its request needs the key, and
    # the routine below reads the goal it just joined back from the feed.
    if args.command == "help":
        print(HELP_TEXT)
        return 0

    if args.command == "join" and not _run_join(args, RichUI(console)):
        return 1

    if args.compass_path:
        requested_path = Path(args.compass_path).expanduser()
        path = _resolve_compass_path(args.compass_path)
        if requested_path != path and console:
            console.print(f"[yellow]Using fallback path:[/yellow] {path}")
    else:
        path = _default_compass_path()

    payload = fetch_platform_shared_goals()
    if payload is None:
        print(
            "Shared Goals platform unavailable; Compass.md left unchanged.",
            file=sys.stderr,
        )
        return 1

    # The commit flow reads what the person wrote in Compass.md (a ticked
    # line, a typed line) BEFORE the file is rendered from the platform: a
    # render first would drop those lines, and nothing would be left to offer.
    created = 0
    if not args.no_sync_completed:
        created = sync_compass_tasks(path, payload, RichUI(console))
        if console:
            console.print(f"[green]Created commits:[/green] {created}")
        else:
            print(f"Created commits: {created}")
        # Commits changed the platform: read the feed again, or the file is
        # rendered from a stale payload and the committed lines stay in it.
        if created:
            payload = fetch_platform_shared_goals() or payload
    try:
        update_compass_markdown(payload, path)
    except OSError as error:
        # Never a word of success when the note was not written: a note that
        # cannot be read is left as it is (see `update_compass_markdown`).
        print(f"Compass.md not updated: {error}", file=sys.stderr)
        return 1

    # One explicit final line: the operator reads the terminal after the flow
    # and needs a single-glance verdict of what the run accomplished.
    if console:
        console.print(
            f"[green]Shared Goals:[/green] {created} commit(s) created, Compass.md updated"
        )
    else:
        print(f"Shared Goals: {created} commit(s) created, Compass.md updated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
