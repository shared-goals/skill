---
name: shared-goals
description: >
  Shared Goals platform skill for AI agents. Use when a user wants to
  join a shared goal, set a personal contract, log a commit, check
  status of active goals, or manage personal life areas.
---

# Shared Goals

Shared Goals is an open platform for joining shared purposes, committing time,
and tracking progress together with others.

⛔ PITFALL: Never mention concrete skill names, area names, personal mappings,
or user-specific data in this file or any tracked file. All personal
configuration lives exclusively in references/ which is gitignored.

⛔ PITFALL (agent): the git repo lives at this skill directory.
Remote: git@github.com:shared-goals/skill.git
Work directly there — never clone to /tmp to edit.
To sync: cd . && git pull / git push

## Local Skill Setup

This skill lives as a git repo tracked against `git@github.com:shared-goals/skill.git`:

```bash
# This skill directory IS the git repo
cd .
git status   # check sync
git push     # publish changes
```

`references/` is gitignored — personal area yaml files live there, never committed.
When adding files to SKILL.md schema, push to GitHub so the public skill stays current.

## Core Entities

- **Goal** — a shared purpose people join (public, invite-only, or personal)
- **Contract** — your personal time commitment to a goal (e.g. "1 hour/week")
- **Commit** — a logged unit of progress against your contract
- **Instruction** — expert-authored action plan for a goal

## Four Dimensions

A **Contract** carries the sphere — `dimension`, exactly one of the four —
because it says what the member's work on the goal is mostly about; it is the
member's own perception and is required when a Contract is created. A Goal carries
no spheres.

| Dimension | Meaning |
|-----|---------|
| `faith` | Acting in uncertainty toward a meaningful path |
| `will` | Obligations, contracts, routine |
| `feeling` | Creativity, hobbies, subjective experience |
| `mind` | Analysis, knowledge, cognitive work |

**Hunger-first:** show dimensions in order from least-fed to most-fed.
A Commit feeds only its Contract's dimension. Daily Compass takes the order from the platform's `dimension_order` (never-fed first); the list below is only the fallback when the platform is unavailable, and the output is then flagged.

## Dimensions order

faith, will, feeling, mind

## Key Workflows

See [Shared Goals PRD](https://github.com/shared-goals/prd) for full workflow details.

### Quick reference
- **Join a Goal** → find → review → set Contract → confirm
- **Log a Commit** → identify Contract → record time + done + next_step → tag `dimension_tag` → flag `is_happy_moment`
- **Check Status** → list contracts → show Social Capital

## Git Setup

This skill directory is the git repo:
```bash
cd .
git remote -v  # → git@github.com:shared-goals/skill.git
```
`references/` is gitignored — never committed. Personal area yamls stay local only.

When publishing changes to SKILL.md:
```bash
git add SKILL.md
git commit -m "..."
git push
```

## API Reference

Daily Compass can read the platform-backed next-step feed when these variables
are available in the environment or `~/.hermes/.env`:

- `SHARED_GOALS_API_BASE_URL`
- `SHARED_GOALS_AGENT_KEY_ID`

Implemented endpoints — EVERY `/api/v1` route requires the `X-Agent-Key-Id`
header; a missing or deactivated key answers `401` (uniform contract, never a
422 validation error). The list follows the instance repository's `main`; a
running instance may still be on an older build, so probe a route once before
relying on it (an unknown route answers `404 Not Found` with no `detail` code):

- `GET /api/v1/goals` → catalog search over PUBLIC goals only — `personal` and
  `invite` goals never appear in it, not even under a matching query; join a
  non-public goal by exact goal id through the contract POST below
- `GET /api/v1/compass/next-steps` → active joined-contract `next_step` items
- `GET /api/v1/compass/shared-goals` → dimension-grouped goals with hunger days (the Compass.md payload)
- `GET /api/v1/contracts` → active contracts
- `POST /api/v1/contracts/{contract_id}/commits` → log a Commit — also the ONLY write path for a goal's `next_step`. `kind`: `report` (default) or `planning` — a planning commit stores `done` NULL (no prefill), carries the new plan on `next_step`, and feeds hunger exactly like a report; its minutes default to 1
- `PATCH /api/v1/contracts/{contract_id}` → update `time_minutes` / `is_active` only (cannot set `next_step`)
- `POST /api/v1/goals` → create a Goal; `POST /api/v1/goals/{goal_id}/contracts` → join with a Contract — the body must carry `dimension` (`faith` | `will` | `feeling` | `mind`), the one sphere of this Contract

Partner connectors and Instructions (the member's agent reads, the partner
owner's agent writes):

- `POST /api/v1/partners` → the partner owner's agent registers a connector (`partner_id`, a lowercase slug) owned by that user
- `POST /api/v1/contracts/{contract_id}/subscription` → the member links a Contract to one partner (`partner_id`); one subscription per Contract
- `GET /api/v1/partners/{partner_id}/subscriptions` → for the owner only: each subscribed Contract with the member (username, display name, public repo), the goal and the Commits; `?commits_since=<ISO time>` keeps only later Commits
- `POST /api/v1/contracts/{contract_id}/instructions` → the owner's agent drafts an Instruction (`title`, `body`) for a subscribed Contract; `PATCH /api/v1/instructions/{id}` edits a draft or publishes it (`status: published`)
- `GET /api/v1/contracts/{contract_id}/instructions` → the member's published Instructions with a status read from Commits carrying `source_ref = "instruction:<id>"`: `proposed`, then `accepted` (a planning Commit), then `completed` (a report Commit)
- `GET /api/v1/contracts/{contract_id}/advice` → `recommended_next_steps` are the published, still-unanswered Instructions; without any, the platform's plain recommendation

Every write carries `"user_approved": true`. The compass feed lists a member's
published Instructions under the goal as `instructions`, and a partner owner's own
drafts under the owner's Contract for the same goal as `drafts`. A goal's `next_step` is not stored on the Contract: it is read from the LATEST
commit with a non-null `next_step`. Adding or replacing next steps therefore
always goes through a Commit POST.

### Instructions in the compass routine

A published Instruction is a step line under the member's goal in Compass.md:
`Instruction from <partner> — <title>: <body>`. The standard commit flow handles it:

- the line stays in the plan → one question offers to accept it; yes creates a
  planning Commit with `source_ref = instruction:<id>` (the Instruction becomes `accepted`)
- the line is ticked done → the goal's report Commit refers to that Instruction (`completed`)
- the line is deleted → nothing is sent

A partner owner sees their own drafts under their own Contract for the same
goal as `Draft Instruction — <title>: <body>`; the flow asks, per draft, whether
to publish it. A completed Instruction is not rendered again.

### Partner owner: the drafting job

`scripts/partner_drafts.py` drafts Instructions for one partner's subscribed
members from the Commits they made since the previous run. It is the shared
code of every partner connector; a partner adds only a local file:

- `references/partners/<partner_id>.md` (never committed): optional YAML front
  matter with `provider`, `model` (default: the Hermes `auxiliary` model) and
  `tags` (default `[wtd, published]`: the public experience of the Text in the
  Hindsight bank), then the prompt that tells the model what this partner is
  and what a good Instruction looks like
- `runtime/partner-<partner_id>.json`: the moment of the last run

For every Contract the job first recalls from the Text what fits the goal and
the member's latest Commit, and gives those memories to the model with the
Commits. An unreachable memory bank is logged, and the draft is written without
the Text.

```bash
uv run --project scripts python scripts/partner_drafts.py --partner agent-forge --dry-run
uv run --project scripts python scripts/partner_drafts.py --partner agent-forge
```

With nothing new the job exits without calling the model. Drafts are saved in
the instance and wait for the owner's approval in the compass routine above.

⛔ PITFALL: a `--dry-run` must not advance the last-run marker — otherwise the
real run that follows asks only for Commits after the dry run and drafts
nothing for what the dry run saw.

⛔ PITFALL: a partner prompt must say who the member is NOT: without "the member
is not the connector's owner and their agent is not the owner's agent", the
model names the owner's agent in drafts meant for a stranger.

Scheduled run: a small no-agent entrypoint in `~/.hermes/scripts/` calls the job
with the proxies of `.env` cleared, prints nothing on a quiet run and passes on
errors; register it with Hermes cron:

```bash
hermes cron create "15 * * * *" --name "Agent Forge drafts" \
  --script partner_agent_forge.py --no-agent
```

The schedule is the first positional argument (`hermes cron create` has no
`--schedule` flag); `--script` must point into `~/.hermes/scripts/`.

⛔ PITFALL: the parser treats every non-empty line under a goal as a task, so a
new line rendered from the payload (Instructions, drafts) must also be added
to the platform-known steps in `detect_user_added_steps` — otherwise the
commit flow reads it as a step the user typed and moves it to `## Quick Tasks`.
A goal's report Commit carries one `source_ref`: when several Instructions are
ticked done at once, only the first is marked completed.

⛔ PITFALL: the goal is rendered by two writers — `build_platform_lines` (digest
lines) and `render_shared_goals_section` → `update_compass_markdown` (Compass.md)
— and they drift: test every new rendered line through BOTH, with a test on the
Compass.md section, not only on the digest lines. The commit flow reads drafts
and Instructions from the payload, so it will ask the owner to publish a draft
the file does not show when the section writer lags behind.

⛔ PITFALL: never assert a rendered `hunger:Nd` value in a test — hunger is days
since `last_fed_at`, so the value grows while the test ages; assert the label's
shape (` #<dimension> hunger:`), not its number.

### MCP server for chat sessions

`scripts/sg_mcp.py` lets an agent use the platform from a chat. It needs only
Python (standard library, nothing to install) and the same two variables above
(read from the environment, else from the Hermes `.env` of the profile).

⛔ PITFALL: keep it standard-library only and do not make it import
`shared_goals_platform.py` — that client pulls in `daily_compass_shared` and
`yaml`, and a member's machine may have nothing to install. Register it once
per agent (pipe the answer: `mcp add` asks `Enable all N tools?` and stops a
non-interactive shell):

```bash
printf 'y\n' | hermes [-p <profile>] mcp add shared-goals --command python3 --args <skill>/scripts/sg_mcp.py
hermes [-p <profile>] mcp list   # shared-goals, 12 tools
```

A server for a member's cloud agent follows the same shape: one file, stdlib
only, saved under the agent's home; registration and files survive a stop and
start of the agent.

Tools: `sg_get_me`, `sg_search_goals`, `sg_get_contracts`, `sg_get_compass`,
`sg_create_contract`, `sg_create_commit`, `sg_subscribe`, `sg_get_instructions`,
`sg_get_advice`, `sg_list_subscriptions`, `sg_create_instruction`,
`sg_publish_instruction`. Read tools are free to call; a write tool acts for the
member and is called only after the member agreed to that exact change.

Planned platform calculations:

- dimension hunger order
- daily projection across contracts
- happy-moment rate per dimension

Local `references/*.yaml` area files remain the fallback/config layer while the
platform feed grows.

## Model vs Execution separation

This skill owns the **model** (what an area is). Execution logic (what to do with areas) lives in workflow skills like `sg-daily-compass`.

| What stays here | What moves to workflow skills |
|---|---|
| Area definitions (name, dimensions, skill, status, notes) | Prompts (what to ask each skill) |
| Entity schema (Goal, Contract, Commit) | Algorithm (how to run compass) |
| API contract | Output template |
| Git setup, pitfalls (repo-specific) | Operational pitfalls (cron, fallback, etc.) |

## Daily Compass

The Daily Compass is the daily companion projection: *"What do my areas say about today?"*

It's implemented as daily-compass.py script in this skill.

Morning cron behavior for MVP:

- Morning run outputs the day's focus checklist — into the agent's channel (Telegram), never into the file.
- The checklist comes from Hermes-generated `AreaContext` output.
- `update_compass_markdown` (the single Compass.md writer, called by `make compass-update`) regenerates exactly ONE section: `## Shared Goals`. Every other part of the note — preamble, `## Quick Tasks`, any user section — is preserved verbatim in place; a first-generation file is bootstrapped with an empty `## Quick Tasks` section.
- `## Shared Goals` is fully generated and grouped by `faith`, `will`, `feeling`, `mind`.
- Completed `[x]` items under a goal are offered as commit proposals (interactive confirm).
- The interactive flow renders through `rich` (a declared dependency of `scripts/`) and ends with one explicit success line — `Shared Goals: N commit(s) created, Compass.md updated` — the operator reads the terminal after the flow and needs a single-glance verdict.
- A task line pasted under a goal that is not a platform step is offered as a planning commit (`kind=planning`, `done` empty, `next_step` = the goal's remaining steps, minutes default 1). The candidate lines are SHOWN first, only then comes the Add-question — a question about invisible content cannot be answered. If declined or non-interactive, the line moves to `## Quick Tasks` — never silently dropped.
- Any non-empty content line under a goal headline is a task — bullet, checkbox, tab indent or bare text; nothing a user types under a goal may be invisible to the parser (an invisible line is silently wiped by regeneration). The checkbox only marks completion, and the renderer normalizes everything back to `- [ ]`.
- The vault-side launcher: the workplace repo's thin `make shared-goals-profile` target delegates to `scripts/setup_shared_goals.py`, which owns the whole onboarding: a consent gate (default No), three REQUIRED values (instance URL, agent key id, private vault path) with re-ask on empty, `.env` upsert through `env_file.py`, idempotent re-runs, a non-tty skip, and finally the `Shared Goals` terminal profile installed into the vault's Terminal plugin (via `terminal_profile.py`). The profile must mirror the plugin's own written shape exactly (string `successExitCodes`, key order — the plugin validates strictly); the installer keeps a one-time `.bak` and skips silently when the plugin is absent. The plugin reads its config at startup — a profile installed while Obsidian is running takes effect after a restart.

## Workplace and vault (user-side model)

The user's workspace is two-part, and both parts live in Obsidian: a **public
workplace** — a clone of the forkable text repository (content + Makefile/CI
machinery, edited in Obsidian with a terminal extension) — and a **private
vault** with personal notes and `Compass.md`, never published. The difference
between the parts is publishability, not "Obsidian vs non-Obsidian".

⛔ PITFALL: operator-facing make targets (`compass-update`,
`shared-goals-profile`, the install onboarding) live in the WORKPLACE repo,
never in this skill repo — a fork user receives the whole machinery by forking
the workplace, so extracting a workplace target into the skill repo creates a
second entry (DRY regression) and breaks the fork story. This skill repo
carries connector LOGIC only.

`make install` links the two parts only with explicit consent: when `.env`
lacks any of API URL / agent key id / private vault path, it asks one gate
question; on yes, all three become REQUIRED (empty input re-asked), are saved
to `.env`, and the `Shared Goals` terminal profile is installed into the
vault. Non-TTY runs skip silently. The `compass` shell alias
(`alias compass='make -C <workplace> compass-update'`, written behind a marker
comment) is offered on EVERY setup run — idempotent, declined by default, and
a foreign existing `compass` alias is reported and never touched — so a
configured machine still gets the offer without re-running onboarding.

⛔ PITFALL: an idempotent offer-step must run on EVERY path out of the setup
flow. An "already configured" short-circuit that returns before the offer
leaves every existing installation forever without the feature — only value
collection may be skipped when the config is complete.

## Public texts (manifests) architecture

Decided and implemented platform direction (endpoints live on the instance —
verify against the live schema before calling them):

- A user's public text connects to the platform through ONE nullable instance
  column `users.public_repo` (repo URL), written by the member's agent via
  `PATCH /api/v1/me`; NULL means "no public manifest" — the null-ness IS the
  flag, no separate boolean. Public listing: `GET /api/v1/texts`, whitelist
  fields only (username, display_name, public_repo).
- The bond is platform registration, never git ancestry. The delivery doors
  are live: `text-forge install` (existing repos, dry-run by default) and a
  template repo (new authors); forking the workplace repo remains a legacy
  door (see Workplace and vault above).
- ⛔ PITFALL: platform data that changes at runtime and is queried (user
  attributes, registrations) lives in the instance DB — read the live schema
  (models.py, app.py) BEFORE proposing new platform data structures.
  Git-file registries duplicate the DB as a second source of truth; git owns
  content and build config only.
- Machinery shipped into an author's repo must be a FROZEN facade (thin
  workflow calling the text-forge reusable workflow by a moving major tag,
  thin Makefile delegating to the pip package); living logic stays in
  versioned artifacts (pip releases, workflow tags, skill pulls). Machinery
  updates must never require merges in author repos.
- Connector features degrade gracefully with no obligations: install-only
  (no platform, no Hermes) still delivers full build/publish value;
  registration and agent features are strictly additive.
- Full design and rejected alternatives: `references/public-manifests.md`.

### Registering a public text (agent procedure)

Triggers: «подключи/зарегистрируй мой текст на платформе», «покажи тексты
платформы», «сними мой текст с платформы». All three run one script (env from
the workplace `.env`; it never prints the agent key):

1. Confirm the repo really is a text project — `mkdocs.yml` present and its
   `nav:` covers the content. Otherwise stop and say what is missing.
2. Ask the author to confirm the exact repo URL before writing anything.
3. Write: `uv run --project <skill-dir>/shared-goals/scripts python sg_register_text.py --repo <url>`
   (prints current value, then the updated one) — or `--clear` to un-publish.
4. Verify with `--list`: the author's line must appear (drop out, when cleared).

## Area File Format

Each file in `references/` defines one area. Filename = area identity.
One file per area — DRY, no duplication across dimensions.

```yaml
# references/example-area.yaml
name: Example Area               # human-readable name
dimensions: [faith, will]        # one or more: faith | will | feeling | mind
skill: skill-name                # hermes skill to call for status, or null
status: active                   # active | TBD
notes: ""                        # human-readable description (for ls references/)
```

Files in `references/` are gitignored. Never commit them. Never reference
specific area names or skill names in this SKILL.md.

Daily Compass full runs include live platform data from
`GET /api/v1/compass/next-steps` when configured. Selected-area debug runs keep
using local `references/*.yaml` only.

### Checking the platform-backed area's current state

- The area keeps no state of its own beyond the API. To see what it reports
  right now, run `scripts/daily-shared-goals-status.py` read-only from the
  skill's scripts dir (the same boundary script the morning run calls). Do not
  reconstruct the state from the morning run log: `<stamp>.log` embeds whole
  LLM/area dumps on very long lines, and per-area `.log` files are not written
  for every area.
- Compass.md is rendered by the skill version installed on the machine that runs
  the routine. When a rendered line is missing on another machine, compare that
  checkout's `git log -1` with the agent host's unpushed commits before
  diagnosing the feed or the data — a commit that exists only on the agent
  host reaches a laptop only after a push and a pull.
  vault host is another machine, read the note over ssh. The section is fully
  regenerated, so its `hunger:Nd` counts can lag the live feed by one tick
  between renders — trust the boundary output for the current numbers.
- The area carries exactly two levels: a goal headline (`#tag` + `hunger:Nd`)
  and the step lines split from the goal's `next_step` text. There is no
  milestone entity in the area or the platform schema — if asked for
  "milestones", say so and scope it with the author before adding anything.

Recommendation-only run (prints the rendered compass, sends nothing):

```bash
python3 shared-goals/scripts/daily-compass.py

# Send one Telegram message per area plus a status message (cron and `make compass-run`):
python3 shared-goals/scripts/daily-compass.py --send

# If using a local Makefile wrapper: positional area names go in COMPASS_ARGS,
# never `--areas`:
make compass-run COMPASS_ARGS="<area> --dry-run"
```

## Compass signal

Write one short phrase about today's Shared Goals direction based on the prompt drafts.
## Daily Compass troubleshooting

Debug a bad or degraded Daily Compass run from the trace log, not from the sent message:

1. Read the newest `logs/<stamp>.log` in this skill directory (one per run; `<stamp>.<area>.log` for per-area detail). The sent Telegram message is a render — it hides what failed.
2. The log is split into named phases: `Phase 1: boundary scripts`, `Phase 2: signal prompts`, `Phase 3: signal responses`, then render/delivery. Match the symptom to a phase: raw boundary JSON in the output means Phase 3 failed entirely; `[ERR:hermes_unavailable]` is the sentinel value `run_hermes_raw()` returns on any LLM-call exception — grep the log for `auxiliary call failed` to see the real error.
3. Do not trust cron status: a run where every signal fails can still report `ok`. Check `Phase 3 area signal complete: processed=X, failed=Y` in the log before concluding health.
4. The signal pipeline resolves its LLM endpoint from the Hermes config (`scripts/compass/llm.py`, `resolve_endpoint`). After any `hermes update` or config-schema migration, grep that resolver against the current `~/.hermes/config.yaml` provider section BEFORE assuming the pipeline is broken elsewhere — a schema rename makes every call fail instantly with `elapsed=0.0s`, which distinguishes config mismatch from a network/model problem (real network failures have elapsed > 0 and retries).
5. Boundary scripts that need `hermes_cli` or `hermes_state` must NOT import them directly or expect `~/.hermes/hermes-agent/venv/` — there is no venv; hermes-agent is a uv project. Run `uv --directory ~/.hermes/hermes-agent run python -c "..."` in a subprocess and parse its JSON stdout (fall back to `~/.hermes/tools/uv-*/uv` when `uv` is not on PATH).
6. When reproducing a boundary failure, run the failing command under the pipeline's interpreter (`PYTHONPATH=<shared-goals-scripts> uv run ...`), not the login shell — environment leaks (e.g. `UV` exported by `uv run`) only appear there, and a clean-shell success proves nothing.
7. Strip `UV` from the env of any subprocess that invokes `make`: `uv run` exports `UV=<path-to-uv>`, and a child Makefile using `UV ?= uv run` then expands it to the bare binary, turning `uv run <cmd>` into `uv <cmd>` and failing with an unrecognized-subcommand error.

8. To know what a cron entry actually runs, read `~/.hermes/cron/jobs.json`:
   `no_agent` jobs carry their runnable in the `script` field (`prompt` is
   null for them); `last_run_at` / `last_status` / `failure_streak` give run
   health. A cron `ok` says the entry ran — never what it wrote: map each
   artifact to its writer before blaming a stale file on the cron (grep the
   writers — after the interactive-mode cut, `update_compass_markdown` has one
   caller left in the skill scripts: `compass-update.py`, the `make
   compass-update` entry. The morning cron runs the boundary script, which only
   prints JSON and never writes the note).

9. Platform commits store `created_at` as naive UTC, not local time — add the
   timezone offset before correlating a database record with a laptop run.
   To attribute a mystery commit to the code path that created it, recompute
   the `source_ref` digest (first 16 hex of sha256 over
   `{goal_id, completed, incomplete}` with json sort_keys) for each candidate
   hypothesis and compare — the digest identifies the exact call site.
10. Commits carry `kind` (`report` | `planning`). A planning commit is a
   small but real work investment: `done` stays NULL (the instance no longer
   prefills it from the previous plan), the new plan rides its `next_step`,
   and it feeds hunger like any commit — the user's stance: a small step
   toward the goal beats nothing. Planning minutes are prompted with default
   1: blank must not mean zero, because zero would make it not-work.
11. Interactive sync tests and probes must force the tty: `sync_compass_tasks`
   gates every prompt on `sys.stdin.isatty()`, so without a forced tty the
   flow silently takes the non-interactive path (no questions, lines just move
   to `## Quick Tasks`, exit 0). Build probe Compass.md files by rendering
   with `update_compass_markdown` and injecting lines into THAT text —
   hand-written fixture-style headlines (`**Title** #tag`) do not match the
   live renderer shape (`- **Title #tag hunger:0d**`), parse to zero goals,
   and the failure is silent.
12. With `rich` a declared dependency, a test fake must not call the real
   `Confirm`/`Prompt` — pytest's stdin capture raises OSError instead of the
   EOF-to-default fallback a real pipe shows; answer through the fake's
   canned-answer seam. Pin prompt ORDER with an event-recording subclass (one
   shared `events` list for notes and asks) — two parallel lists cannot
   assert that lines are shown before the question. Capture rich output with
   `capsys`; a mocked `sys.stdout` misses `console.print`.

## Refactoring the compass core (KISS/DRY/YAGNI/TDD)

For `daily-compass.py`, `daily_compass_shared.py`, `compass/*`, and the
Compass.md writers:

1. Read the target files whole first, rank findings by principle (dead
   code / vestigial params / DRY / TDD gaps), present options — the user
   decides the scope before edits.
2. Grep `del <param>` for vestigial parameters (a `del x` first line marks
   a dead argument kept for an old call shape) — the cheapest, safest
   deletions after any migration.
3. Add tests for untested pure functions BEFORE refactoring them — the
   edge cases (odd fractional date digits, boundary-age splits, sort
   orders) are the regression traps.
4. Commit pending fixes before starting the refactor pass — never mix a
   bug fix and a refactor in one diff review.
5. Do not unify parallel validation layers without a trigger: the
   pydantic `compass.models` layer and the hand-rolled
   `is_valid_*`/`serialize_*` express the same contract, but `area-test.py`
   binds to the hand-rolled one — unification is churn until one fails.
6. Do not trust an automated dead-symbol scan: `from __future__ import
   annotations` turns annotation-only references into strings, so an AST
   scan reports live functions as dead. Confirm by occurrence count
   (`grep -rho "\bNAME\b" scripts/ areas/ | wc -l`).
7. After deleting a layer, grep for the symbols it owned and lint-filter
   to `F`: the residue is the import, the fixture field, and the test
   local that existed only to feed it.

## Instance deploy notes

Deploy steps and live-data surgery procedures for the running instance are
local operational knowledge: they live in this skill's gitignored
`references/deploy-surgery.md` and are not published with the repo.

## Area signal

Select one most-hungry Shared Goal and keep only its line for execution.

1. Prioritize exactly one Shared Goal by hunger and contract pressure.
2. Delete every other LineContext; keep only the selected goal's line.
3. Keep the selected goal's LineContext `signal` exactly as provided — it is already a copyable prompt for the next Hermes agent step, synthesized from the goal and relevant read-only Hindsight recall.
4. Preserve the selected goal's hashtag in the title.
5. Keep AreaContext `signal` empty.
