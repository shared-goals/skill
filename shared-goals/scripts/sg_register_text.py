#!/usr/bin/env python3
"""Register, clear or list a member's public text on the Shared Goals platform.

Public-text registration is one nullable instance column (`users.public_repo`),
written by the member's own agent key — so this script is the only place the
write happens, and it never prints the key it authenticates with.

Configuration comes from the environment, optionally topped up from a `.env`
(cwd by default): existing environment values always win over file values, and
`--base-url` / `--key-id` win over both.

Exit codes: 0 ok · 1 the instance rejected the call or was unreachable · 2 bad
usage or an unconfigured machine (nothing was attempted).
"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError

from env_file import load_env_file
from shared_goals_platform import get_profile, list_public_texts, set_public_repo

BASE_URL_ENV = "SHARED_GOALS_API_BASE_URL"
KEY_ID_ENV = "SHARED_GOALS_AGENT_KEY_ID"

# A repo URL is a scheme, a host, then the path — which is normally one
# owner/repo segment, but a repo may live deeper (GitLab subgroups, forge
# subpaths), so the path is unrestricted. What is rejected: a non-http(s)
# scheme, a missing host, and whitespace (a sign of a pasted-with-newline URL).
# Being stricter than the instance here catches typos before a write, instead of
# leaving a dead entry in the public listing that nobody can read as broken.
REPO_URL_RE = re.compile(r"^https?://[^/\s]+(/[^\s]*)?$")
MAX_REPO_URL_LEN = 512

# Dash-separated display line: `username — display_name — repo`.
ENTRY_SEPARATOR = " — "


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Register, clear or list public texts on the Shared Goals platform."
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--repo", metavar="URL", help="register this repo as your public text"
    )
    mode.add_argument(
        "--clear", action="store_true", help="unregister the public text (set null)"
    )
    mode.add_argument(
        "--list", action="store_true", help="print the platform's public texts"
    )
    parser.add_argument(
        "--env-file",
        default=".env",
        metavar="PATH",
        help=f"file with {BASE_URL_ENV} / {KEY_ID_ENV} (default: .env in cwd)",
    )
    parser.add_argument("--base-url", metavar="URL", help=f"override {BASE_URL_ENV}")
    parser.add_argument("--key-id", metavar="ID", help=f"override {KEY_ID_ENV}")
    return parser.parse_args(argv)


def load_env_into(env_file: str | os.PathLike[str]) -> list[str]:
    """Merge a `.env` into os.environ (existing keys win) and report what is missing.

    Returns the names of the still-missing required variables — names only, never
    values, so the caller can print them safely.
    """
    path = Path(str(env_file)).expanduser()
    if path.exists():
        for key, value in load_env_file(path).items():
            os.environ.setdefault(key, value)

    return [
        env for env in (BASE_URL_ENV, KEY_ID_ENV) if not os.environ.get(env, "").strip()
    ]


def validate_repo_url(url: str) -> str | None:
    """Return an error message for a repo URL that cannot be registered, else None."""
    if len(url) > MAX_REPO_URL_LEN:
        return f"repo URL is too long ({len(url)} chars, max {MAX_REPO_URL_LEN})."
    if not REPO_URL_RE.match(url):
        return (
            "repo URL must be an http(s) URL with a host and no whitespace "
            "(e.g. https://github.com/user/text-repo)."
        )
    return None


def _field(value) -> str:
    """Render one profile field; an absent value reads as `none`, not blank."""
    text = str(value).strip() if value not in (None, "") else ""
    return text or "none"


def _profile_line(profile) -> str:
    """Render `username — display_name — repo` from a profile/texts entry."""
    profile = profile if isinstance(profile, dict) else {}
    return ENTRY_SEPARATOR.join(
        _field(profile.get(key)) for key in ("username", "display_name", "public_repo")
    )


def _report_api_error(exc: Exception) -> int:
    """Translate an instance rejection into a user-facing line + exit code."""
    detail = str(exc)
    if isinstance(exc.__cause__, HTTPError):
        code = exc.__cause__.code
        if code == 401:
            # The key id IS the credential here: say what is wrong without echoing it.
            print("agent key rejected (invalid or inactive)")
            return 1
        if code == 422:
            print(f"Instance rejected the value: {_detail_body(detail)}")
            return 1
    print(f"Platform call failed: {detail}")
    return 1


def _detail_body(text: str) -> str:
    """Pull the instance's error detail out of a `Prefix: {json}` message."""
    _, _, raw = text.partition(":")
    try:
        payload = json.loads(raw.strip())
    except (ValueError, TypeError):
        return text
    detail = payload.get("detail") if isinstance(payload, dict) else payload
    if isinstance(detail, str):
        return detail
    return json.dumps(detail, ensure_ascii=False)


def _do_register(clear: bool, repo_url: str | None) -> int:
    """Show the current registration, write the new one, show the result."""
    try:
        # Print the previous value before the write: the user must be able to
        # see what this command overwrote (or removed).
        print(f"Current: {_profile_line(get_profile())}")
        updated = set_public_repo(None if clear else repo_url)
    except RuntimeError as exc:
        return _report_api_error(exc)
    print(f"Updated: {_profile_line(updated)}")
    return 0


def _do_list() -> int:
    try:
        payload = list_public_texts()
    except RuntimeError as exc:
        return _report_api_error(exc)
    if payload is None:
        # Only an unreachable instance reads as None, so this line can never be
        # confused with a listing that is genuinely empty.
        print("Platform unavailable: no response from the instance.")
        return 1
    texts = payload.get("texts") if isinstance(payload, dict) else None
    texts = texts if isinstance(texts, list) else []
    if not texts:
        print("No public texts registered.")
        return 0
    for entry in texts:
        if isinstance(entry, dict):
            print(_profile_line(entry))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    # CLI overrides land in the environment first, so they outrank the file
    # (which only fills gaps) and the client reads one source as always.
    if args.base_url:
        os.environ[BASE_URL_ENV] = args.base_url
    if args.key_id:
        os.environ[KEY_ID_ENV] = args.key_id

    if args.repo is not None:
        error = validate_repo_url(args.repo)
        if error:
            # Usage errors are part of the dialog: printed, with 2 as the signal.
            print(error)
            return 2

    if args.env_file:
        missing = load_env_into(args.env_file)
        if missing:
            print(
                "Missing configuration: "
                + " ".join(missing)
                + f". Put them in {args.env_file} or pass --base-url / --key-id."
            )
            return 2

    if args.list:
        return _do_list()
    return _do_register(clear=args.clear, repo_url=args.repo)


if __name__ == "__main__":
    raise SystemExit(main())
