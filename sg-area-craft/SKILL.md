---
name: sg-area-craft
description: Use when editing Daily Compass areas. Test-first contracts.
version: 1.1
author: shag
license: MIT
metadata:
  hermes:
    tags: [shared-goals, daily-compass, areas]
    related_skills: [shared-goals]
---

# sg-area-craft

Shared Goals area engineer for deterministic, test-first editing.

This skill is for three jobs:
1. Diagnose failing area compatibility checks.
2. Enhance an existing area safely.
3. Craft a new area and verify it end-to-end.

Use this skill when working on Daily Compass areas under `areas`.

## Entry points

This skill can be invoked from Hermes TUI or from Makefile.

Hermes TUI style:

```text
area: <area>
direction: <what to change>
```

Makefile wrapper:

```bash
make area-craft <area> <direction>
```

Wrapper behavior (current architecture):

```bash
hermes -s sg-area-craft -z "area: <area> direction: <direction>"
```

Input contract:
- `area` is required.
- `direction` is required.
- If either is missing, stop and return usage.

## Architecture map (source of truth)

Paths below are relative to the root of the `shared-goals/skill` checkout.
The core scripts are tracked; area skills and reference YAML are supplied by
the local installation, not by a fresh clone.
- Area reference YAML: `shared-goals/references/<area>.yaml`
- Area skill: `areas/<skill-name>/SKILL.md`
- Boundary script: `areas/<skill-name>/scripts/daily-<area>-status.py`
- Validator: `shared-goals/scripts/area-test.py`
- Boundary conformance suite: `shared-goals/scripts/test_boundary_conformance.py`
- Runtime preview: `shared-goals/scripts/daily-compass.py`

Edit the checkout, not a separately installed copy.

## Non-negotiable contract

From the repository root, validate the public contract with the locked project dependencies:

```bash
(cd shared-goals/scripts && uv run --locked python -m pytest test_boundary_conformance.py -q)
```

The default tests use synthetic areas. To check a real area, add `--boundary-script /path/to/daily-example-status.py` to the same command. Review that script first: it runs more than once and can access configured services. The separate `--live` flag enables tests marked `live`. If your installation supplies the `make area-test` and `make compass-fast-run` wrappers used below, run them from the directory owning that Makefile.

Execution priority:
1. Pass `make area-test AREA=<area>`.
2. Keep edits minimal and local.
3. Run `make compass-fast-run <area>` for behavior preview.

Validator-sensitive rules:
1. `## Area signal` section must exist.
2. Area guidance must be enumerated sequentially (`1.`, `2.`, ...).
3. Each enumerated step should start with an allowed action verb.
4. Guidance must explicitly reference `AreaContext `signal`` and `LineContext `signal``.
5. Do not include `## Line signal` section.
6. Boundary payload must be strict and script-executable.

Boundary payload shape (operational):
- Top-level: `key`, `name`, `dimension`, `status`, `reason`, `signal`, `lines`.
- `status` is one of `ok`, `TBD`, `error`.
- `lines` is a list of objects with string fields: `title`, `url`, `body`, `signal`.

## Operating modes

Before choosing mode, do this:
1. Resolve `<area>` from input.
2. Run `make area-test AREA=<area>` once to get baseline.
3. Choose Mode A, B, or C from actual state (existing/failing/new).

### Mode A: Diagnose existing area

Use when user says "fix make area-test AREA=<area>" or shares failing output.

Steps:
1. Run `make area-test AREA=<area>`.
2. Read failing check names and details.
3. Map each failure to file-level fixes using the failure map below.
4. Apply minimal edits only.
5. Re-run `make area-test AREA=<area>` until all checks pass.
6. Run `make compass-fast-run <area>` to preview runtime output.

Loop rule:
- Fix only checks that are currently failing.
- Do not rewrite unrelated sections.

### Mode B: Enhance existing area

Use when area already exists and user asks for behavior/tone/schema change.

Steps:
1. Locate YAML, SKILL.md, and boundary script for the area.
2. Decide if change is guidance-only or boundary-data change.
3. For guidance changes, edit only `## Area signal` with strict numbered steps.
4. For data changes, keep boundary script deterministic and JSON-only.
5. Run `make area-test AREA=<area>`.
6. Run `make compass-fast-run <area>`.

Enhancement scope rule:
- If direction is tone/style only, edit only `## Area signal`.
- If direction mentions schema/validation/boundary, edit script and/or YAML as needed.

### Mode C: Craft new area

Use when area does not exist yet.

Steps:
1. Create reference YAML at `shared-goals/references/<area>.yaml`.
2. Create skill directory `areas/<skill-name>/`.
3. Add SKILL.md with frontmatter `name` matching YAML `skill`.
4. Add boundary script at `scripts/daily-<area>-status.py`.
5. Ensure boundary script prints exactly one JSON object.
6. Ensure `## Area signal` is enumerated and scope-explicit.
7. Run `make area-test AREA=<area>`.
8. Run `make compass-fast-run <area>`.

Creation minimum:
- New area is not complete until both commands succeed AND the boundary
  conformance suite passes (see Non-negotiable contract).
- Not-yet-implemented areas get a stub boundary script: payload
  `status="TBD"`, `reason="not_implemented"`, one line with
  `body="Not implemented yet"`. It keeps the area visible in the compass as a
  reminder and passes the conformance suite from day one.

## Failure-to-fix map

Use this map directly from area-test output.

- `yaml_exists` fail:
  - Create missing reference YAML in `shared-goals/references`.

- `yaml_name`, `yaml_dimensions`, `yaml_dimensions_valid`, `yaml_status`, `yaml_skill` fail:
  - Fix YAML fields and allowed values.

- `skill_found` fail:
  - Ensure skill frontmatter `name` exactly matches YAML `skill`.

- `boundary_exists` fail:
  - Add `scripts/daily-<area>-status.py` in area skill.

- `boundary_exec` fail:
  - Ensure script exits 0 and prints valid JSON object.

- `boundary_area_context_validated` fail:
  - Add/fix required top-level keys and string field types; no extra keys (only `status`, `reason`, `lines`, optional `signal`/`ts`).
  - Ensure `status` is `ok|TBD|error` and every line has a non-blank `title`.

- `boundary_key_match`, `boundary_name_match`, `boundary_dimension_match` fail:
  - Align boundary output with YAML key/name/dimension.

- `boundary_line_context_schema` fail:
  - Ensure every line has string `title`, `url`, `body`, `signal`.

- `boundary_line_signals_empty` fail:
  - Boundary scripts must emit `signal=""` on every LineContext. The LLM signal step fills signals, never the script. If `hermes -z` or any internal call returns a `signal` field, discard it and use empty string.

- `area_signal_guidance_enumerated` fail:
  - Rewrite `## Area signal` into sequential `1..N` lines.

- `area_signal_directive_verbs` fail:
  - Start each step with action verbs like `Analyze`, `Add`, `Delete`, `Set`, `Keep`, `Update`.

- `area_signal_scope_addresses` fail:
  - Add explicit text for `AreaContext `signal`` and `LineContext `signal``.

- `line_signal_section_removed` fail:
  - Remove `## Line signal` section completely.

- `area_signal_guidance_no_duplication` fail:
  - Remove generic JSON-contract prose from area guidance; keep area-specific instructions only.

## Area signal template (safe default)

Use this when guidance needs reset:

```markdown
## Area signal

1. Analyze all lines and identify the most relevant facts for this area.
2. Add one concise phrase to AreaContext `signal` describing today's practical direction.
3. Add short line-level notes to LineContext `signal` for only the most actionable lines, and keep non-actionable lines empty.
```

## Boundary script template (safe default)

Import the semantic timeout constant for the request type from `daily_compass_shared`. Never hardcode seconds.

```python
payload = {
    "key": "<area>",
    "name": "<Area Name>",
    "dimension": "<faith|will|feeling|mind>",
    "status": "ok",
    "reason": "",
    "signal": "",
    "lines": [
        {
            "title": "...",
            "url": "",
            "body": "",
            "signal": "",
        }
    ],
}
```

## Validation protocol (always)

Run in this order after every edit:

```bash
make area-test AREA=<area>
make compass-fast-run <area>
```

If tests fail, fix only the reported contract violations and re-run.

## LLM execution script

Use this exact command sequence:

```bash
make area-test AREA=<area>
# if fail: edit only files implied by failing checks
make area-test AREA=<area>
# repeat until pass
make compass-fast-run <area>
```

Allowed edit targets:
- `shared-goals/references/<area>.yaml`
- `areas/<skill-name>/SKILL.md`
- `areas/<skill-name>/scripts/daily-<area>-status.py`

Disallowed behavior:
- Do not invent extra files or compatibility wrappers.
- Do not edit unrelated areas.
- Do not stop after analysis without re-running `make area-test AREA=<area>`.

## Required report format

When done, output exactly these sections:
1. `Detected mode`: A/B/C.
2. `Files changed`: list of touched files.
3. `Checks fixed`: failing check names that became PASS.
4. `Validation`: final output summary of `make area-test AREA=<area>` and `make compass-fast-run <area>`.
5. `Residual risk`: one line, or `none`.

## Debugging technique: PATH shim for secret shell-outs

When an interactive prompt (password, passphrase) appears mid-pipeline but no
obvious script issues that command, wrap the suspect binary with a logging
shim early in PATH — record argv, exit non-zero — and rerun. The shim's log
identifies the caller without grep-guessing across skills. Applies to any
child process that only misbehaves with a TTY (under `</dev/null` it fails
fast and graceful degradation hides it, which is exactly why tests pass while
interactive runs prompt).

## Boundary script error output

When a boundary script cannot fetch data (IMAP timeout, missing credentials, API error), put the **raw error message** in LineContext `body`. Do not wrap it in "Error is Ok: ..." or similar softening — the LLM signal step and the user need to see what actually failed.

## LLM calls from Daily Compass

Compass model calls are stateless chat completions in `compass/llm.py` against the
configured provider; they open no Hermes session and no memory provider, so a run
cannot write memory as a side effect. Only `model` and `provider` are resolved
(`resolve_model()` in `daily-compass.py`) and carried on `CompassCallState`.

- Use `BOUNDARY_SCRIPT_TIMEOUT_SECONDS` for boundary processes.
- Use `HERMES_SIGNAL_TIMEOUT_SECONDS` for ordinary area and compass synthesis.
- Parse the response for JSON via `parse_json_object` when the call contract requires JSON.
- On timeout or error, return a LineContext with the raw error message in `body` and empty `signal`.
- **Never build a client, argv, or provider lookup in an area.** Provider resolution
  lives in `compass/llm.py`; a second reader of the config schema breaks on the next
  Hermes migration while the first one keeps working.
- Memory access is recall-only (`compass/memory.py`); a recommendation is not a fact
  and must never be retained.
- Delivery is the one place a Hermes CLI subprocess is legitimate (`compass/deliver.py`
  calls `hermes send`). Do not conclude "no Hermes subprocess anywhere" from the
  stateless model path — check both.
- Hermes `llm_request` middleware plugins never see these calls — do not
  install a plugin expecting it to affect Compass traffic; provider-specific
  request behavior belongs in the client that sends the request.

## Guardrails

1. Prefer smallest edit set that makes checks pass.
2. Never add compatibility shims for old formats.
3. Keep boundary scripts deterministic, compact, and data-focused.
4. Keep guidance concrete and operational, not philosophical.
5. Do not skip validation.
6. Use semantic timeout constants from `daily_compass_shared` — never hardcode timeout values in area scripts, daily-compass, or area-test.

## Pitfall: `status: debug` in area YAML fails area-test

AGENTS.md mentions `status: debug` as a debug-mode convention, but `area-test.py` only accepts `active` or `TBD` for the `yaml_status` check. Use `status: TBD` for areas under development — it passes the validator while signalling "not yet active". The debug-mode convention from AGENTS.md applies to which areas the Daily Compass runtime includes, not to the area-test validator.

## Pitfall: stdlib-only boundary scripts

Boundary scripts run in the Hermes venv where external packages may not be installed. Prefer stdlib modules (`urllib.request`, `imaplib`, `xml.etree.ElementTree`, `email`, `json`, `re`) over third-party libraries (`caldav`, `icalendar`, `requests`). This avoids `ModuleNotFoundError` crashes and keeps boundary scripts self-contained. If a protocol requires complex parsing (e.g. iCal, MIME), regex + stdlib parsing is usually sufficient for a read-only daily status fetch.

## Pitfall: `hermes -z` in boundary scripts

Each call starts a full Hermes session; boundary scripts run in parallel
(max 4 workers), so several `hermes -z` calls run concurrently. A wrapper
timeout must exceed any inner client timeout so the wrapper reports the
real operation failure. The rest of the `hermes -z` contract — semantic
timeouts, empty signals, graceful degradation, JSON-from-prose — is
covered by Guardrails, the failure map, and the error-output rule above.

## Pitfall: nested-uv env leak breaks make subprocesses

`uv run` exports `UV=<path-to-uv-binary>` into the child environment. A nested `make`
target with a `UV ?=` default then expands to the bare uv binary, turning
`uv run <cli> args` into `uv <cli> args` and failing with an unrecognized-subcommand
error — while the same command works from a plain shell, which hides the cause.
When a boundary script shells out to `make`/another build tool, strip inherited make
override variables (`UV`) from the child env before `subprocess.run(..., env=...)`.

## Pitfall: never ssh to the local host from a boundary script

SSH to the same host prompts for a password when `authorized_keys` drifts —
the run hangs or degrades. Run local commands with `subprocess.run` directly;
reserve ssh for remote hosts (BatchMode for non-interactive callers). Find a
hidden ssh caller with the PATH-shim technique above; boundary scripts call
transitive helpers the conformance suite never discovers, so grep those for
`"ssh"` too.

## Pitfall: hermes-agent is a uv project, not a venv

Boundary scripts that need `hermes_cli` / `hermes_state` run under the compass
venv where those packages are absent, and `~/.hermes/hermes-agent/venv/` does
not exist. Resolve the interpreter as
`uv --directory ~/.hermes/hermes-agent run python` (`shutil.which("uv")`,
fallback glob `~/.hermes/tools/uv-*/uv`), pass the call as a single command
string split with `shlex.split`, and import inside the child script. A resolver
that checks for a `venv/bin/python` path silently returns None — the caller then
fails with a misleading "not available"/empty result. The single owner of this
resolution is `get_hermes_python()` / `run_hermes_python()` in
`daily_compass_shared.py` — use them, never re-implement the resolver.

## Keep local areas private

The public repository ignores `areas/`. Never force-add private area files here.

## Removing a provider/billing line from an area

A subscription that was turned off removes the line in THREE places, or a stale
error line keeps shipping: (1) the boundary script — fetch function, line builder,
and the call in `main()`; (2) the area SKILL.md — output format, `## Area signal`
steps, and frontmatter triggers; (3) any per-line signal guidance numbering must be
re-enumerated after deletion.

## Pitfall: public-repo hygiene in scripts and tests

The repo is public: fixtures and fallback defaults carry neutral
placeholders (`tf.test`, `TEST_PROVIDER_KEY`), runtime values come from
env/config, and the pre-commit grep covers `scripts/` too (the full
pattern list lives in the public-repo-audit skill).

## Pitfall: Telegram delivery is slow by design — measure before 'fixing'

One `hermes send` per area message, serialized per chat — a 12-message run
finishing minutes after `render complete` is expected pacing, not a bug.
Keep `SEND_INTERVAL_SECONDS` at/above the per-chat flood envelope (~3s)
and `SEND_TIMEOUT_SECONDS` large enough for a residual flood wait plus one
send. Timing and diagnosis depth: `references/telegram-delivery.md`.

## Pitfall: MCP clients in boundary scripts must match the configured transport

A boundary script with its own MCP client drifts from Hermes `mcp_servers` config
the same way config-key readers do: the client was written for one transport
(streamable-HTTP `url`) while the gateway later switched the server to another
(stdio `command`/`args`/`env`). Always read the transport keys from the config
entry, never hardcode the spawn target or expect a `url`.

## Pitfall: skill scripts reading Hermes config schema

Skill scripts (`compass/llm.py` and friends) read `~/.hermes/config.yaml` directly. After
a Hermes update migrates the config schema (key renames like `custom_providers` →
`providers`), every reader of the old key fails instantly with a lookup error — and
because callers catch exceptions, the failure can stay silent while degraded output
ships. After any Hermes update: grep scripts for `config.get(...)` keys and verify each
against the live schema; and a pipeline that produced zero LLM results must exit
non-zero (fail loud), never render raw boundary output as if it were a normal run.

Prevention beats the grep: keep ONE reader of `~/.hermes/config.yaml`
(`load_hermes_config()` in `daily_compass_shared.py`) and import it everywhere
(area boundary scripts included) — never hand-roll a second
`yaml.safe_load(config_path)` reader. Every scattered reader breaks at once on the
next schema migration; one reader is fixed in one place.

## Manual Compass runs

Use `uv run --project shared-goals/scripts python shared-goals/scripts/daily-compass.py` from the repository root. Omit `--send` for a preview. A SOCKS proxy requires the `httpx[socks]` dependency already declared in that project.

Grep hygiene for the success signature: a GREEN log may still contain the
string `[ERR:hermes_unavailable]` inside a line `body` — Hindsight
observation text echoes old incident notes into boundary output. Judge by
`Stateless auxiliary call failed` count (must be 0) and the surrounding
context of the grep hit, not the hit itself.

## Pitfall: Cron delivery truncates output at 4000 chars

Cron auto-delivery truncates at 4000 chars BEFORE Telegram's own 4096;
the full output is saved to `~/.hermes/cron/output/`. Truncated compass
output in Telegram with full content in the log file = cron delivery
truncation, not a compass bug. Depth: `references/cron-delivery-truncation.md`.

## Pitfall: a test can pin the bug it was written next to

When a fix makes a test fail, read the test before "correcting" the code:
tests written alongside buggy code encode the bug as the expected behavior —
a bad vault path saved to `.env` gets pinned as "skipped, not failed", and
a missing optional dependency gets pinned by every test sizing its answers
by `module is None`. The failing test is evidence about the OLD author's
intent, not about correctness. Rewrite the pin to the correct contract,
keep what genuinely still applies, and never make a suite green by
reverting code to match a test.

## Pitfall: graceful optional-dependency fallbacks mask missing dependencies

A `try: import rich ... except: Console = None` fallback is only honest when
the dependency is declared in the project and both branches are real: an
undeclared "optional" dep is never installed anywhere, the degraded branch
becomes the only live path, and tests quietly adapt to it (canned answer
lists sized by `Confirm is None`) — the suite stays green while the primary
UI never runs. Declare the dependency in the scripts project, sync, then
re-run the suite EXPECTING failures in anything that assumed the degraded
mode, and rewrite those tests against the live branch.

## Pitfall: removing a caller's env export silently retargets the callee's fallback

When a caller stops exporting variables (a Makefile dropping
`set -a; . .env` for a thin-adapter refactor), trace what the callee reads
when they are absent: a shared helper like `load_env_file()` has its own
fallback (the Hermes `.env`) which does not carry the workplace's keys, so
the callee reports "unconfigured/unavailable" while the caller looks
clean. Any thin-invocation refactor must state how config reaches the
script (an explicit `--env-file` argument), and the verification probe
must run with the variables `env -u`-stripped from the controller shell —
the controller's own exported variables hide the gap.

## Examples

```bash
make area-craft weather "fix make area-test AREA=weather"
make area-craft news "remove line signal section and normalize area signal steps"
make area-craft homelab "craft new area contract and pass area-test"
```
