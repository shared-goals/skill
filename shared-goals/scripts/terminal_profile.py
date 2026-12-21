#!/usr/bin/env python3
"""Install a Terminal-plugin profile into an Obsidian vault.

Writes (or upserts) one user profile in
``<vault>/.obsidian/plugins/terminal/data.json`` so the vault's own Obsidian
window can open a terminal running a given command — e.g. the interactive
``sg`` flow.

The Terminal plugin (polyipseity/obsidian-terminal) reads data.json at startup,
so a profile installed while Obsidian is running takes effect after a restart.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

DEFAULT_PROFILE_NAME = "Shared Goals"

# Field set and value types mirror a profile written by the plugin itself, taken
# from a live data.json, key order included. The plugin validates profiles
# strictly, so hand-built profiles must match this shape — note the
# successExitCodes are STRINGS.
PROFILE_TEMPLATE: dict = {
    "type": "integrated",
    "name": "",
    "args": ["-c", ""],
    "environment": [],
    "executable": "/bin/zsh",
    "followTheme": True,
    "platforms": {"darwin": True, "linux": True},
    "pythonExecutable": "python3",
    "restoreHistory": False,
    "rightClickAction": "copyPaste",
    "successExitCodes": ["0", "SIGINT", "SIGTERM"],
    "terminalOptions": {"documentOverride": None},
    "win32Backend": "conpty",
}


def build_profile(command: str, name: str) -> dict:
    """Return the plugin profile for `command`, named `name`.

    The only variable parts are `name` and `args[1]`; everything else is the
    literal shape above (freshly copied, so callers may not alias the template).
    """
    profile = json.loads(json.dumps(PROFILE_TEMPLATE))
    profile["name"] = name
    profile["args"][1] = command
    return profile


def data_json_path(vault: Path) -> Path:
    return vault / ".obsidian" / "plugins" / "terminal" / "data.json"


def write_json_atomic(path: Path, payload: dict) -> None:
    """Replace `path` with serialized `payload` via a same-dir temp + os.replace."""
    tmp = path.with_name(f"{path.name}.tmp")
    tmp.write_text(json.dumps(payload, indent="\t") + "\n", encoding="utf-8")
    os.replace(tmp, path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Install a Terminal profile into an Obsidian vault"
    )
    parser.add_argument("--vault", required=True, help="Path to the Obsidian vault")
    parser.add_argument("--command", required=True, help="Command the profile runs")
    parser.add_argument(
        "--name",
        default=DEFAULT_PROFILE_NAME,
        help="Profile name (default: Shared Goals)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    vault = Path(args.vault).expanduser()
    data_path = data_json_path(vault)

    if not data_path.is_file():
        print("Terminal plugin not installed in the vault — profile skipped")
        return 0

    try:
        data = json.loads(data_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(
            f"Error: {data_path} is not readable as valid JSON ({exc}); leaving it untouched",
            file=sys.stderr,
        )
        return 1
    if not isinstance(data, dict):
        print(
            f"Error: {data_path} does not contain a JSON object; leaving it untouched",
            file=sys.stderr,
        )
        return 1

    profile = build_profile(args.command, args.name)
    profiles = data.get("profiles")
    if not isinstance(profiles, dict):
        profiles = {}
    previous = profiles.get(args.name)

    if previous == profile:
        print(f"Profile '{args.name}' already up to date in {data_path}")
        return 0

    # Escape hatch: keep the first pristine copy, never clobber an existing backup.
    backup = data_path.with_name(f"{data_path.name}.bak")
    if not backup.exists():
        shutil.copy2(data_path, backup)
        print(f"Backup written: {backup}")

    profiles[args.name] = profile
    data["profiles"] = profiles
    write_json_atomic(data_path, data)

    action = "updated" if isinstance(previous, dict) else "added"
    print(f"Profile '{args.name}' {action} in {data_path}")
    print(
        "Restart Obsidian to load the profile (the plugin reads its config at startup)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
