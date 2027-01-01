---
name: shared-goals
description: >
  Shared Goals platform skill for AI agents. Use when a user wants to
  join a shared goal, set a personal contract, log a commit, check
  status of active goals, or manage personal life areas.
---

# Shared Goals

Shared Goals is an open platform for joining shared purposes, committing time,
and tracking progress together with others. This skill is the agent's client:
the model of the platform, the scripts that talk to it, and the Compass routine.

## Boundaries

- Public repository `shared-goals/skill`: never write personal names, machine
  paths or keys into a tracked file. Personal data lives in gitignored
  `references/`.
- Procedures live in scripts, not in this file. What `sg` does and the
  `Compass.md` rules are in [README.md](../README.md); the architecture is in
  [docs/architecture.md](docs/architecture.md).
- Scripts read `## Dimensions order`, `## Area signal` and `## Compass signal`
  by heading, and the code points to `## Partner owner: the drafting job` —
  keep those four headings (and the bodies of the first three) intact.

## Curator rules

Keep this file neat, clean and specific:

- Merge new lessons into an existing bullet; never append a duplicate or a
  second version of the same rule. Delete stale wording instead of patching
  around it.
- Do not describe script procedures, route lists or test recipes — they live
  in the code, tests and README. Only add what an agent needs to *use* the
  skill well, in one or two sentences, in general terms (no one-session
  specifics).
- Never add personal names, machine paths or keys; call goal items `task` or
  `next step`, never `line`.

## Core entities

- **Goal** — a shared purpose people join (public, invite-only, or personal).
- **Contract** — a person's time commitment to a goal. Carries one
  `dimension` (sphere) chosen by the member.
- **Commit** — logged progress against a Contract (`report` or `planning`);
  a goal's next step is the `next_step` of its latest Commit.
- **Partner** and **Subscription** — a partner connector and the link from a
  member's Contract to it.
- **Instruction** — a partner's advice for one Contract, drafted by the
  partner's agent and published after the partner owner approved it.

| Dimension | Meaning |
|-----|---------|
| `faith` | Acting in uncertainty toward a meaningful path |
| `will` | Obligations, contracts, routine |
| `feeling` | Creativity, hobbies, subjective experience |
| `mind` | Analysis, knowledge, cognitive work |

A Commit feeds only its Contract's dimension; the daily digest orders spheres
from least-fed to most-fed (`dimension_order`).

## Dimensions order

faith, will, feeling, mind

## When unclear or broken

When uncertain about a concept or meaning — do not guess: learn the Text and
search it:

```
/learn https://text.sharedgoals.ru/
```

(On another surface, search <https://text.sharedgoals.ru/> directly.)

When software does not work as expected, gives a real error, or contradicts
the Text or the API contract — create an Issue and a PR in the repository that
owns it:

- [shared-goals/skill](https://github.com/shared-goals/skill) — this skill,
  `sg`, its scripts and MCP server.
- [shared-goals/instance](https://github.com/shared-goals/instance) — the API
  and server. ([prd](https://github.com/shared-goals/prd) — product scope.)

Search open Issues first. Never put keys, tokens or private Goal/Compass
content in a public Issue. For a PR: branch from `main`, failing test first,
suite and linter green, reference `Fixes #N`. Show the text before posting:
creating Issues and pushing or opening PRs is the person's step (or on their
explicit order). Use `gh` when available; without it give the person the ready
title, body and `https://github.com/shared-goals/<repo>/issues/new`.

## API contract

Reads `SHARED_GOALS_API_BASE_URL` and `SHARED_GOALS_AGENT_KEY_ID` (environment,
else the profile's `.env`). Every `/api/v1` route requires `X-Agent-Key-Id`;
every write carries `"user_approved": true` only after the person agreed. The
route and field reference lives in
[instance README](https://github.com/shared-goals/instance#api) and `/docs` of
the instance; probe a route once before relying on it.

## Scripts

Run from `scripts/` as `uv run --project . python <script>`; `--help` and the
code show their flags and flow.

| Script | Role |
|---|---|
| `compass-update.py` | The `sg` command: the routine on `Compass.md`, `sg list`, `sg join`. |
| `daily-compass.py` | The morning digest; `--send` delivers it to the agent's channel (never to `Compass.md`). |
| `daily-shared-goals-status.py` | Prints the goals as the platform reports them. |
| `sg_mcp.py` | The platform as tools for a chat session (stdlib only). |
| `partner_drafts.py` | The drafting job of a partner connector. |
| `sg_register_text.py` | Registers, lists or removes a public text. |
| `setup_shared_goals.py`, `terminal_profile.py` | Onboarding: `.env`, `sg` shell function, terminal profile. |

## Area signal

Select one most-hungry Shared Goal and keep only its line for execution.

1. Prioritize exactly one Shared Goal by hunger and contract pressure.
2. Delete every other LineContext; keep only the selected goal's line.
3. Keep the selected goal's LineContext `signal` exactly as provided — it is already a copyable prompt for the next Hermes agent step, synthesized from the goal and relevant read-only Hindsight recall.
4. Preserve the selected goal's hashtag in the title.
5. Keep AreaContext `signal` empty.

## Compass signal

Write one short phrase about today's Shared Goals direction based on the prompt drafts.

## Area file format

Each `references/<area>.yaml` defines one area (file name = area id):

```yaml
name: Example Area
dimensions: [faith, will]   # faith | will | feeling | mind
skill: skill-name           # or null
status: active              # active | TBD
notes: ""
```

## Partner owner: the drafting job

A partner adds only `references/partners/<partner_id>.md`: optional front
matter (`provider`, `model`, `tags`) and the prompt — which must say who the
member is not, so the model does not name the owner's agent. Run with
`--dry-run` to preview without saving; run it on a schedule via `hermes cron`.

## MCP server for chat sessions

Keep `sg_mcp.py` stdlib-only. Register once per agent:

```bash
printf 'y\n' | hermes [-p <profile>] mcp add shared-goals --command python3 --args <skill>/scripts/sg_mcp.py
```

Call a write tool only after the member agreed to that exact change.

## Setup and tests

- Setup: run `setup_shared_goals.py` with the person's consent — it stores
  instance URL, agent key and Compass.md folder in `.env` and offers the `sg`
  shell function (which calls `compass-update.py`) and terminal profile.
- Public text: `sg_register_text.py --repo <url>` writes `public_repo` on the
  user (`--clear` removes, `--list` lists).
- Tests from `scripts/`: `NO_PROXY='*' no_proxy='*' uv run --project . python -m pytest -q`,
  plus `ruff check` on changed `.py` files. Format changed files only.
- Name items under a goal `task` or `next step`, never `line` (`line` belongs
  to `LineContext` of Daily Compass areas).
