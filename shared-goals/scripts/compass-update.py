"""Interactive Compass updater with a plain-text terminal UI.

This script updates Compass.md with platform Shared Goals data and can optionally
create commit records for completed checklist items.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from daily_compass_shared import load_env_file
from shared_goals_platform import (
    FlowStopped,
    bullet,
    bullets,
    create_contract,
    fetch_active_contracts,
    fetch_goal_partners,
    fetch_platform_shared_goals,
    fetch_public_goals,
    indented_block,
    subscribe_contract,
    sync_compass_tasks,
    update_compass_markdown,
)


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


class TerminalUI:
    """The questions and the blocks of the routine, in plain text: one path
    for a terminal and for a pipe. The sync core asks nothing without a
    terminal; this class only asks and shows.

    Owns the interactive prompting for compass-update: the sync loop itself
    lives in shared_goals_platform.sync_compass_tasks.
    """

    def choice(
        self, prompt: str, allowed: list[str], default: str | None = None
    ) -> str:
        """Ask for one value out of `allowed`; a blank answer takes `default`,
        and keeps asking when there is none."""
        hint = " | ".join(allowed)
        shown = f" ({default})" if default else ""
        while True:
            raw = input(f"{prompt} ({hint}){shown}: ")
            value = str(raw or "").strip().lower() or (default or "")
            if value in allowed:
                return value
            print(f"Please choose one of: {hint}")

    def text_answer(self, prompt: str, default: str = "") -> str:
        """One free answer; a blank answer means `default`."""
        return input(f"{prompt}: ").strip() or default

    def yes_no(self, prompt: str, default: bool = True) -> bool:
        shown = " (y)" if default else " (n)"
        raw = input(f"{prompt} [y/n]{shown}: ").strip().lower()
        if not raw:
            return default
        return raw in {"y", "yes"}

    def show_goals(self, goals: list[dict], joined: set[str]) -> None:
        """The goals of the instance as a bullet list: the id and the title,
        the description in an indented block under it; the goals the person
        already joined are marked."""
        if not goals:
            print("No goals on the platform yet.")
            return
        for goal in goals:
            goal_id = str(goal.get("goal_id", ""))
            marks = []
            if goal_id in joined:
                marks.append("joined")
            if goal.get("visibility") == "personal":
                # A private goal is the member's own: nobody else sees it.
                marks.append("private")
            mark = f" ({', '.join(marks)})" if marks else ""
            print(bullet(f"{goal_id} — {goal.get('title', '')}{mark}"))
            print(indented_block(goal.get("description", ""), "    "))
            print()

    def show_commit(
        self,
        goal_title: str,
        goal_tag: str,
        done: list[str],
        next_steps: list[str],
    ) -> None:
        """The Commit the flow asks about: what is ticked under the goal, and
        the next steps that stay open."""
        print(f"Commit for '{goal_title}' {goal_tag}")
        print("  Done:")
        print(bullets(done, "    ") or "    (empty)")
        print("  Next steps:")
        print(bullets(next_steps, "    ") or "    (none)")

    def block(self, title: str, lines: list[str]) -> None:
        """A titled block: one line of text under the other, indented."""
        print()
        print(title)
        for line in lines:
            print(indented_block(line))

    def note(self, message: str) -> None:
        print(message)

    def optional_minutes(
        self, goal_title: str, *, default: int | None = None
    ) -> int | None:
        """Ask for minutes. A blank answer means `default` (None => skip).

        Callers pick the blank semantics: the report flow passes None (skip),
        the planning flow passes 1 (a plan is worth one minute).
        """
        tail = " (blank to skip)" if default is None else f" (blank = {default})"
        while True:
            raw = input(f"Minutes spent on '{goal_title}'{tail}: ").strip()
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
        return (
            input(f"Happy moment for '{goal_title}' (blank if none): ").strip() or None
        )


JOIN_DIMENSIONS = ["faith", "will", "feeling", "mind"]
JOIN_CADENCES = ["daily", "weekly", "monthly", "occasionally"]
JOIN_DIMENSION_HINT = " | ".join(JOIN_DIMENSIONS)
JOIN_CADENCE_HINT = " | ".join(JOIN_CADENCES)


HELP_TEXT = """Commands:
  sg compass          Ask about the Commits and the drafts, then write Compass.md
                      (`sg` alone runs this command)
  sg list             Show the goals of the instance and mark the ones you joined
  sg join <goal_id>   Join a goal with one Contract, then run the routine
                      (the id is the word after # in Compass.md); the partners
                      of the goal are offered for a subscription
  sg help             Show this list
Options of join: --dimension, --cadence, --time; a missing value is asked for
with a default, which Enter keeps."""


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
        choices=["compass", "join", "list", "help"],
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
    ui: TerminalUI,
    field: str,
    raw: str | None,
    allowed: list[str],
    default: str | None = None,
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
        return ui.choice(f"Contract {field}", allowed, default)
    if default:
        return default
    print(f"join needs a {field}: {hint}", file=sys.stderr)
    return None


def _join_defaults(contracts: dict[str, dict]) -> tuple[str | None, str]:
    """The dimension and the cadence the member uses most in their Contracts,
    in that order; the first allowed value breaks a tie. A member without a
    Contract has no usual dimension, and weekly as the cadence."""

    def most_used(field: str, allowed: list[str]) -> str | None:
        counts = Counter(
            str(item.get(field, "")).strip().lower()
            for item in contracts.values()
            if str(item.get(field, "")).strip().lower() in allowed
        )
        return max(allowed, key=lambda value: counts.get(value, 0)) if counts else None

    return most_used("dimension", JOIN_DIMENSIONS), most_used(
        "cadence", JOIN_CADENCES
    ) or "weekly"


def _already_joined(contracts: dict[str, dict], goal_id: str) -> bool:
    """Say so when the member already has a Contract on the goal: a second one
    would put the goal in Compass.md twice."""
    existing = contracts.get(goal_id)
    if not existing:
        return False
    print(
        f"You already joined #{goal_id} "
        f"({existing.get('dimension')}, {existing.get('cadence')})."
    )
    return True


def _run_join(args: argparse.Namespace, ui: TerminalUI) -> bool:
    """Join the goal named after `join`; True on success.

    Every value is settled before the request is sent: on a terminal a missing
    dimension/cadence is asked for, outside one it is an error. A join is one
    Contract and nothing else — no Commit is created for it, and a goal the
    member already joined gets no second Contract.
    """
    goal_id = str(args.goal_id or "").strip().removeprefix("#")
    if not goal_id:
        print(
            "Name the goal to join: sg join <goal_id>, for example sg join sg-adoption. "
            "The id is the word after # in Compass.md, without the #; a # at the "
            "start of a word is a comment in some shells.",
            file=sys.stderr,
        )
        return False
    # A run without a terminal sends nothing before every value that has no
    # default is settled; its Contracts are read right before the request.
    contracts = fetch_active_contracts() if sys.stdin.isatty() else {}
    if _already_joined(contracts, goal_id):
        return True
    dimension_default, cadence_default = _join_defaults(contracts)
    dimension = _collect_join_value(
        ui, "dimension", args.dimension, JOIN_DIMENSIONS, dimension_default
    )
    if dimension is None:
        return False
    cadence = _collect_join_value(
        ui, "cadence", args.cadence, JOIN_CADENCES, cadence_default
    )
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
    if not contracts and _already_joined(fetch_active_contracts(), goal_id):
        return True
    try:
        response = create_contract(
            goal_id, dimension=dimension, cadence=cadence, time_minutes=time_minutes
        )
    except RuntimeError as exc:
        print(f"Join failed: {exc}", file=sys.stderr)
        return False
    contract_id = str((response or {}).get("contract_id", ""))
    print(f"Joined #{goal_id} ({dimension}, {cadence}).")
    print(
        "The goal is in Compass.md: write its first steps under it, then run "
        "`sg` again to offer them as a planning Commit."
    )
    subscribed = offer_partners(ui, contract_id, goal_id)
    if subscribed:
        print(f"Subscribed to: {', '.join(subscribed)}.")
    return True


def offer_partners(ui: Any, contract_id: str, goal_id: str) -> list[str]:
    """List the partners of the goal as a numbered list with the description
    under each, then ask for the numbers to subscribe to. A blank answer, the
    default, skips. Nothing is asked or sent without a terminal.
    Returns the names of the partners the person subscribed to."""
    partners = fetch_goal_partners(goal_id)
    if not partners:
        return []
    print()
    print("Partners of the goal: expert services for its members")
    for number, partner in enumerate(partners, 1):
        name = str(partner.get("name") or partner.get("partner_id", ""))
        print(f"  {number}. {name}")
        print(indented_block(partner.get("description", ""), "     "))
    if not sys.stdin.isatty():
        print("\nRun `sg join` in a terminal to subscribe to a partner.")
        return []
    answer = ui.text_answer("\nSubscribe to (a number or numbers, blank to skip)")
    chosen = {int(word) for word in re.findall(r"\d+", answer)}
    numbers = set(range(1, len(partners) + 1))
    for number in sorted(chosen - numbers):
        print(f"No partner with the number {number}.")
    subscribed = []
    for number in sorted(chosen & numbers):
        partner = partners[number - 1]
        name = str(partner.get("name") or partner.get("partner_id", ""))
        try:
            subscribe_contract(contract_id, str(partner.get("partner_id", "")))
        except RuntimeError as exc:
            print(f"Subscription to '{name}' failed: {exc}", file=sys.stderr)
            continue
        subscribed.append(name)
    return subscribed


def main() -> int:
    args = parse_args()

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

    if args.command == "list":
        goals = fetch_public_goals()
        if goals is None:
            print("Shared Goals platform unavailable.", file=sys.stderr)
            return 1
        joined = set(fetch_active_contracts())
        TerminalUI().show_goals(goals, joined)
        return 0

    if args.command == "join" and not _run_join(args, TerminalUI()):
        return 1

    if args.compass_path:
        requested_path = Path(args.compass_path).expanduser()
        path = _resolve_compass_path(args.compass_path)
        if requested_path != path:
            print(f"Using fallback path: {path}")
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
        try:
            created = sync_compass_tasks(path, payload, TerminalUI())
        except FlowStopped:
            print(
                "Stopped. Compass.md stays as you left it: "
                "change the lines and run `sg` again."
            )
            return 0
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
    print(f"Shared Goals: {created} commit(s) created, Compass.md updated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
