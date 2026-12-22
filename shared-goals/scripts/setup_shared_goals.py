"""Shared Goals onboarding: ask for what `.env` lacks, save it, wire the vault.

Run with no arguments, it configures the `.env` beside this skill: a member
needs no workplace repository. This is also the whole interactive half of
`make install`. It used to be ~40 lines of
shell in a content repo's Makefile — a `while :` loop per key, a hand-rolled
`grep -v`/`mv` upsert, and a `$HOME`-prefix dance — which made it untestable and
made every behavior change a fork-rebase event. It lives here, in the connector
skill, so the workplace repo's `make install` stays one thin call and the flow
moves with `git pull`.

What it does, in order:

  1. reads `.env` next to the workplace (see env_file.load_env_file);
  2. when any of the three keys below is missing, asks ONE consent question —
     a machine that is already configured asks nothing on re-run;
  3. on consent, all three become required: empty input is re-asked, Ctrl-C or
     EOF stops the questions and leaves the machine as it was;
  4. writes each answer to `.env` (upsert: one key, everything else verbatim);
  5. installs the `Shared Goals` Terminal profile into the private vault, so the
     Compass flow opens from Obsidian's own window.

The three keys
--------------

  SHARED_GOALS_API_BASE_URL  platform API root, without `/api/v1`
  SHARED_GOALS_AGENT_KEY_ID  which agent key this workplace writes with
  OBSIDIAN_VAULT_PATH        the private vault (personal notes, Compass.md)

Consent matters because step 5 writes into the user's Obsidian config; that is
never done silently, and it is why the gate is one question rather than three.

Non-TTY: with no terminal to ask in, the script reports what is missing and exits
0 — `make install` on a CI runner or over ssh -T must not fail over a question
nobody can answer. Exit 1 only when something was actually attempted and failed.

Stdlib only; importing this module has no side effects.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from env_file import load_env_file, upsert_env_value

API_URL_KEY = "SHARED_GOALS_API_BASE_URL"
AGENT_KEY_ID_KEY = "SHARED_GOALS_AGENT_KEY_ID"
VAULT_PATH_KEY = "OBSIDIAN_VAULT_PATH"

#: The keys onboarding owns, in the order they are asked. All three are required
#: once the user consents: a half-configured integration produces a terminal
#: profile that opens and then fails on a missing URL, which is a worse answer
#: than asking again.
REQUIRED_KEYS: tuple[str, ...] = (API_URL_KEY, AGENT_KEY_ID_KEY, VAULT_PATH_KEY)

#: What the user is asked for each key, and what a refused empty answer says.
#: Russian by design: the interactive flow is Russian-facing, and a mixed-language
#: prompt reads like a bug rather than a choice.
QUESTIONS: dict[str, str] = {
    API_URL_KEY: "  Shared Goals API URL (без /api/v1): ",
    AGENT_KEY_ID_KEY: "  Agent key id: ",
    VAULT_PATH_KEY: "  Путь к приватному Obsidian vault (например ~/Documents/MyVault): ",
}

CONSENT_QUESTION = "Настроить интеграцию с платформой Shared Goals? [y/N] "
REQUIRED_HINT = "  warn  значение обязательно (Ctrl-C чтобы выйти)"

EXIT_OK = 0
EXIT_FAILED = 1

Ask = Callable[[str], str]
Say = Callable[..., None]


class Declined(Exception):
    """The user said no, or gave up at the prompt (Ctrl-C / EOF)."""


class OnboardingError(Exception):
    """A step that was attempted and failed; the message is what the user sees."""


def ask_line(prompt: str, *, ask: Ask | None = None) -> str:
    """One line from the terminal, stripped.

    A refusal — Ctrl-C or EOF — is raised by the terminal, and by a scripted
    asker in tests, the same way: as KeyboardInterrupt/EOFError. It propagates as
    Declined so every question site refuses identically, without each one having to
    remember which exception a give-up looks like.
    """
    try:
        if ask is not None:
            return ask(prompt).strip()
        print(prompt, end="", flush=True)
        return input().strip()
    except (EOFError, KeyboardInterrupt):
        if ask is None:
            print()
        raise Declined from None


def expand_home(value: str) -> str:
    """`~/x` -> `$HOME/x`.

    `.env` stores the path as the user typed it, so a re-run shows the same text
    they wrote; only the value handed to the vault lookup is expanded. A value
    without a leading `~` passes through untouched, including `$HOME/...`, which
    is left literal on purpose — env_file does not interpolate, and neither does
    this, so the file says what it means.
    """
    if value == "~":
        return str(Path.home())
    if value.startswith("~/"):
        return str(Path.home() / value[2:])
    return value


def missing_keys(values: dict[str, str]) -> list[str]:
    """The required keys with no (or empty) value — the reason onboarding runs."""
    return [key for key in REQUIRED_KEYS if not values.get(key)]


def collect_answers(
    values: dict[str, str], *, ask: Ask | None = None
) -> dict[str, str]:
    """Ask for every required key that is missing; keep the ones already set.

    Returns the complete set (existing values included), so the caller can install
    the profile from the result without reading `.env` again. Each answer is
    re-asked while empty: an empty URL saved "successfully" would produce a
    profile that opens and fails, and the user would blame the profile.
    """
    answers = {key: values.get(key, "") for key in REQUIRED_KEYS}
    for key in REQUIRED_KEYS:
        if answers[key]:
            continue
        while True:
            value = ask_line(QUESTIONS[key], ask=ask)
            if not value:
                print(REQUIRED_HINT)
                continue
            if key == VAULT_PATH_KEY and not Path(expand_home(value)).is_dir():
                # A bad path must not reach .env: every later `sg`
                # would run against a vault that is not there.
                print(f"  warn  vault directory not found: {expand_home(value)}")
                continue
            answers[key] = value
            break
    return answers


def write_answers(env_path: Path, answers: dict[str, str]) -> list[str]:
    """Save each answer to `.env`; returns the keys actually written.

    A key whose stored value already equals the answer is left alone, so running
    onboarding twice rewrites nothing and `.env` keeps its mtime.
    """
    written: list[str] = []
    for key in REQUIRED_KEYS:
        value = answers.get(key, "")
        if not value:
            continue
        upsert_env_value(env_path, key, value)
        written.append(key)
    return written


#: What terminal_profile.py says when the vault has no Terminal plugin. Matching
#: the script's own wording keeps the two honest with each other: if the wording
#: changes, the test that pins this pair fails rather than the message drifting
#: into a claim the installer cannot support.
NO_PLUGIN_MARKERS = ("Terminal plugin not installed", "profile skipped")


def install_terminal_profile(
    vault: str,
    command: str,
    name: str,
    *,
    runner: Callable[..., object] | None = None,
) -> bool:
    """Install the profile through terminal_profile.py; False = nothing to install.

    Goes through the sibling script rather than importing it: terminal_profile owns
    the JSON shape the Terminal plugin validates, and one place to know that shape
    is the point.

    Returns whether the vault config was written. terminal_profile exits 0 both when
    it writes a profile and when the vault has no Terminal plugin installed, so the
    exit code alone cannot tell "the profile is in Obsidian" from "this vault has
    nothing to install into" — and a line claiming the latter as the former would
    send the user looking for a profile that was never written. The distinction is
    read from the script's own report instead of being guessed at here: the answer
    is captured from the very run the install does, not by running it twice.
    """
    script = Path(__file__).resolve().parent / "terminal_profile.py"
    if not script.is_file():
        raise OnboardingError(f"script not found: {script}")
    cmd = [
        sys.executable,
        str(script),
        "--vault",
        vault,
        "--command",
        command,
        "--name",
        name,
    ]
    # One invocation, either the real one (output captured) or the test's stand-in
    # (which reports what the script would have printed). Never both, and never a
    # second run just to ask what the first one said.
    if runner is None:
        import subprocess

        # check=False: the exit code is inspected below and turned into an
        # OnboardingError with the captured output, so no exception is wanted here.
        done = subprocess.run(cmd, capture_output=True, text=True, check=False)
        code = int(done.returncode)
        text = (done.stdout or "") + (done.stderr or "")
    else:
        result = runner(cmd)
        code = result if not isinstance(result, dict) else int(result.get("code", 0))
        text = result.get("output", "") if isinstance(result, dict) else ""
    if code != 0:
        raise OnboardingError(
            f"terminal profile not installed (exit {code}) — vault {vault}"
        )
    return not any(marker in text for marker in NO_PLUGIN_MARKERS)


COMMAND_NAME = "sg"
COMMAND_MARKER = "# added by shared-goals setup"
SKILL_SCRIPTS = Path(__file__).resolve().parent


def _home_relative(text: str) -> str:
    """`~`-prefixed where possible: a line read by hand now and then, and a
    path through `$HOME` survives a username change."""
    home = str(Path.home())
    if text == home:
        return "~"
    if text.startswith(home + "/"):
        return "~/" + text[len(home) + 1 :]
    return text


def sg_command(workplace: str) -> str:
    """The routine as one command: the skill's script and the `.env` of the
    folder given (a workplace, or the skill's own folder).

    `sg` is a shell function around this line, and the vault's Terminal
    profile runs the line itself (that shell reads no rc file).
    """
    skill = _home_relative(str(SKILL_SCRIPTS))
    env_file = _home_relative(str(Path(workplace).expanduser() / ".env"))
    return f"uv run --project {skill} python {skill}/compass-update.py --env-file {env_file}"


def ensure_shell_alias(rc_file: str, workplace: str, *, ask: Ask | None = None) -> str:
    """Offer the `sg` shell command in the user's rc file.

    Returns: "added" | "present" | "declined" | "foreign". A pre-existing
    `sg` command NOT written by this setup is never touched — it is the
    user's own binding and this tool does not know its meaning. `sg` is
    appended; no other line of the rc file is changed or removed.
    """
    path = Path(rc_file).expanduser()
    line = f'{COMMAND_NAME}() {{ {sg_command(workplace)} "$@"; }}'
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    for raw in existing.splitlines():
        if raw.startswith((f"{COMMAND_NAME}()", f"{COMMAND_NAME} ()")):
            if COMMAND_MARKER in raw or line in raw:
                return "present"
            return "foreign"
    answer = ask_line(f"Add `{COMMAND_NAME}` shell command to {path}? [y/N] ", ask=ask)
    if answer.strip().lower() not in {"y", "yes"}:
        return "declined"
    with path.open("a", encoding="utf-8") as handle:
        if existing:
            if not existing.endswith("\n"):
                handle.write("\n")
            handle.write("\n")
        handle.write(f"{COMMAND_MARKER}\n{line}\n")
    return "added"


def profile_command(workplace: Path) -> str:
    """The command the vault profile runs.

    The vault's Terminal opens a NON-interactive shell: it carries none of the
    user's PATH setup, so `uv` (installed via Homebrew or the astral
    installer) is invisible to a bare shell. The command therefore
    bootstraps the two standard uv locations itself: `~/.local/bin` (astral
    installer convention) and the Homebrew environment (both Mac prefixes; a
    no-op elsewhere). An already-initialized environment is unaffected.
    """
    env_init = (
        'export PATH="$HOME/.local/bin:$PATH"; '
        'eval "$(/opt/homebrew/bin/brew shellenv 2>/dev/null '
        '|| /usr/local/bin/brew shellenv 2>/dev/null)"; '
    )
    return env_init + sg_command(str(workplace))


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="setup-shared-goals.py",
        description="Configure the Shared Goals integration (.env + vault profile).",
    )
    parser.add_argument(
        "--env-file",
        default=str(SKILL_SCRIPTS.parent / ".env"),
        help="the .env to read and write (default: the .env beside this skill)",
    )
    parser.add_argument(
        "--workplace",
        default=str(SKILL_SCRIPTS.parent),
        help="folder that keeps the .env of a relative --env-file "
        "(default: this skill's own folder)",
    )
    parser.add_argument(
        "--profile-name",
        default="Shared Goals",
        help="Terminal profile name (default: Shared Goals)",
    )
    parser.add_argument(
        "--shell-rc",
        default=str(Path.home() / ".zshrc"),
        help="Shell rc file for the `sg` command (default: ~/.zshrc)",
    )
    parser.add_argument(
        "--no-profile",
        action="store_true",
        help="write .env only; do not touch the vault",
    )
    parser.add_argument(
        "--default",
        dest="defaults",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="accept this value for KEY instead of asking it; repeat "
        "the flag, or set SETUP_SHARED_GOALS_DEFAULTS to a "
        "comma-separated list. With every value given, the .env is "
        "written without a terminal: that is how an agent installs "
        "the skill for a person.",
    )
    return parser.parse_args(argv)


def _default_answers(args: argparse.Namespace) -> dict[str, str]:
    defaults: dict[str, str] = {}
    items = list(args.defaults or [])
    items += [
        x for x in os.environ.get("SETUP_SHARED_GOALS_DEFAULTS", "").split(",") if x
    ]
    for item in items:
        key, sep, value = item.partition("=")
        if sep and key.strip() in REQUIRED_KEYS and value.strip():
            defaults[key.strip()] = value.strip()
    return defaults


def run(
    args: argparse.Namespace,
    *,
    ask: Ask | None = None,
    runner: Callable[..., object] | None = None,
    isatty: bool | None = None,
) -> int:
    """The flow itself; `ask`/`runner`/`isatty` are the seams tests use."""
    say = print
    env_path = Path(str(args.env_file))
    if not env_path.is_absolute():
        env_path = env_path.expanduser()
    values = load_env_file(env_path)
    gaps = missing_keys(values)

    if not gaps:
        say(f"  ok    Shared Goals integration configured ({env_path})")
        status = _install_profile(args, values, env_path, runner=runner, say=say)
        if status != EXIT_OK:
            return status
        return _offer_alias(args, ask=ask, say=say)

    # Values the person gave and an agent passes need no terminal and no
    # question: the request is complete, so it is written.
    defaults = _default_answers(args)
    for key, value in defaults.items():
        if key in gaps and value:
            values[key] = value
    gaps = missing_keys(values)
    if not gaps:
        return _write_and_finish(
            args, values, env_path, ask=ask, runner=runner, say=say, tty=False
        )

    tty = sys.stdin.isatty() if isatty is None else isatty
    if not tty:
        say(
            f"  skip  Shared Goals integration is not configured ({env_path}) "
            "and stdin is not a terminal"
        )
        say(f"        missing: {', '.join(gaps)}")
        return EXIT_OK

    if not _consent(ask=ask):
        say("  skip  Shared Goals integration not configured")
        return EXIT_OK

    try:
        answers = collect_answers(values, ask=ask)
    except Declined:
        say("  skip  Shared Goals integration not configured")
        return EXIT_OK
    return _write_and_finish(
        args, answers, env_path, ask=ask, runner=runner, say=say, tty=tty
    )


def _write_and_finish(
    args: argparse.Namespace,
    answers: dict[str, str],
    env_path: Path,
    *,
    ask: Ask | None,
    runner: Callable[..., object] | None,
    say: Callable[[str], None],
    tty: bool,
) -> int:
    """Write the `.env`, then what a terminal can still gain: the vault
    profile and the `sg` command. Without a terminal the next step is named."""
    written = write_answers(env_path, answers)
    say(f"  ok    wrote {len(written)} key(s) to {env_path}")
    status = _install_profile(args, answers, env_path, runner=runner, say=say)
    if status != EXIT_OK:
        return status
    if not tty:
        say("  next  run `sg list` to see the goals of the instance")
        return EXIT_OK
    return _offer_alias(args, ask=ask, say=say)


def _offer_alias(args: argparse.Namespace, *, ask: Ask | None = None, say=print) -> int:
    """The `sg` shell command: same flow, any terminal. Offered, never
    forced; a foreign existing command is reported and left alone. Runs on
    every setup so that a configured install can still gain the
    command without re-running the full onboarding."""
    try:
        alias = ensure_shell_alias(
            args.shell_rc, str(Path(args.workplace).resolve()), ask=ask
        )
    except Declined:
        alias = "declined"
    if alias == "added":
        say(
            f"  ok    `sg` command added to {args.shell_rc} (restart your shell or `source` it)"
        )
    elif alias == "foreign":
        say("  warn  a foreign `sg` command already exists — left untouched")
    elif alias == "present":
        say("  ok    `sg` command already present")
    return EXIT_OK


def _consent(*, ask: Ask | None = None) -> bool:
    answer = ask_line(CONSENT_QUESTION, ask=ask).lower()
    return answer in ("y", "yes")


def _install_profile(
    args: argparse.Namespace,
    answers: dict[str, str],
    env_path: Path,
    *,
    runner=None,
    say=print,
) -> int:
    if args.no_profile:
        return EXIT_OK
    vault = expand_home(answers.get(VAULT_PATH_KEY, ""))
    if not vault:
        say("  skip  no vault path, terminal profile not installed")
        return EXIT_OK
    if not Path(vault).is_dir():
        say(f"  skip  vault directory not found: {vault}")
        return EXIT_OK
    try:
        written = install_terminal_profile(
            vault,
            profile_command(Path(args.workplace)),
            args.profile_name,
            runner=runner,
        )
    except OnboardingError as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_FAILED
    if written:
        say(
            f"  ok    terminal profile '{args.profile_name}' -> {vault} "
            "(takes effect after an Obsidian restart)"
        )
    else:
        # The vault is real and configured; only the Terminal plugin is missing, so
        # the integration is complete except for the launcher. Not a failure: the
        # user installs a plugin in Obsidian, and a loud error here would read as
        # "your vault is broken".
        say(
            f"  skip  Terminal plugin not installed in {vault} — profile not written "
            "(install it in Obsidian: Settings → Community plugins → Terminal)"
        )
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else list(argv))
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
