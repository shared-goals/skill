#!/usr/bin/env python3
"""Read and upsert a workplace `.env` file without disturbing the rest of it.

The `.env` next to a text workplace is user-owned: it holds the platform URL,
the agent key id and the private vault path, and the user edits it by hand. So
an upsert must touch exactly one key — comments, blank lines, unrelated keys and
their order survive verbatim — and the rewrite goes through a same-dir temp +
os.replace so a crash mid-write leaves the old file intact.

No interpolation: `$HOME` in a value is stored and returned as written. Shell
sourcing would expand it and silently rewrite the user's intent into whatever
`HOME` happens to be, so expansion is left to the caller (expanduser).

Stdlib only; importing this module has no side effects.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

__all__ = ["load_env_file", "upsert_env_value"]

# KEY=value — key must look like a shell identifier; anything else is not an
# assignment and is skipped (see the load contract below).
ASSIGNMENT_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$")


def _coerce(path: str | os.PathLike[str]) -> Path:
    return Path(os.path.expanduser(str(path)))


def _unquote(value: str) -> str:
    """Strip one matching pair of surrounding quotes; leave the rest alone."""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]
    return value


def load_env_file(path: str | os.PathLike[str]) -> dict[str, str]:
    """Parse `KEY="value"` / `KEY=value` lines into a dict.

    Contract:
      * comments (`#...`) and blank lines are skipped;
      * lines that are not `KEY=VALUE` are skipped (fail-soft — a stray note in
        the file must not break onboarding);
      * values are unquoted once and NOT interpolated (`$HOME` stays `$HOME`);
      * a key defined twice takes its last definition;
      * a missing file reads as an empty dict.
    """
    file_path = _coerce(path)
    values: dict[str, str] = {}
    try:
        text = file_path.read_text(encoding="utf-8", errors="replace")
    except (OSError, FileNotFoundError):
        return {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = ASSIGNMENT_RE.match(stripped)
        if not match:
            continue
        values[match.group(1)] = _unquote(match.group(2).strip())
    return values


def upsert_env_value(
    path: str | os.PathLike[str], key: str, value: str
) -> None:
    """Set `key="value"` in `path`, creating the file when absent.

    Unrelated lines (comments, blanks, other keys) keep their text and order; an
    existing definition of `key` — quoted or not — is replaced in place, so
    repeated upserts never stack duplicate keys. Writing a value that is already
    stored rewrites byte-identical content, which makes the operation idempotent.
    """
    file_path = _coerce(path)
    new_line = f'{key}="{value}"'
    lines: list[str] = []
    replaced = False
    try:
        original = file_path.read_text(encoding="utf-8", errors="replace")
    except (OSError, FileNotFoundError):
        original = ""
    for line in original.splitlines():
        match = ASSIGNMENT_RE.match(line.strip())
        if match and match.group(1) == key:
            if not replaced:
                lines.append(new_line)
                replaced = True
            continue  # drop any later duplicate of the same key
        lines.append(line)
    if not replaced:
        lines.append(new_line)

    file_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = file_path.with_name(f"{file_path.name}.tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(tmp, file_path)
