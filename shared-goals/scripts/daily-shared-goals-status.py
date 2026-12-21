#!/usr/bin/env python3
"""Shared Goals platform boundary/status script.

Prints boundary JSON for the `shared-goals` area. The interactive Compass
commit flow lives in `compass-update.py` (the `sg` command).
"""

from __future__ import annotations

import json

from daily_compass_shared import (
    load_env_file,
    make_boundary_payload,
)
from shared_goals_platform import build_platform_lines, fetch_platform_shared_goals


def main() -> int:
    load_env_file()
    payload = fetch_platform_shared_goals()
    if payload is None:
        print(
            json.dumps(
                make_boundary_payload(
                    status="error", reason="platform_unavailable", include_ts=True
                )
            )
        )
        return 0

    lines = build_platform_lines(payload)
    out = make_boundary_payload(
        status="ok" if lines else "TBD",
        reason="" if lines else "shared_goals_empty",
        lines=lines,
        include_ts=True,
    )
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
