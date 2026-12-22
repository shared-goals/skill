# Architecture of the skill set

Background for an agent that works on the scripts or sets up the Daily Compass. The person-facing summary is in the [README](../../README.md).

## Architecture Boundary

The WTD workflow illustrates two distinct uses of Markdown:

- **Private context:** `Compass.md` is a local Obsidian note. It is used by the
	agent as working context for Shared Goals commits, next steps, and explicit
	user-approved updates. The note itself stays local. The connector sends structured requests to the platform API; Daily Compass can also send derived context to the configured model and deliver its report to Telegram when sending is enabled.
- **Public context:** a WTD repository (the reference is `bongiozzo/whattodo`) is a public
	collection of reflective essays. `wtd-content-analyze`, a skill of the
	[Text Forge repository](https://github.com/shared-goals/text-forge), uses Hindsight to find relevant ideas and
	checks quotations against the published text or source checkout. The text,
	not the memory projection, is authoritative.

This repo is the Hermes client connector for the Shared Goals platform. It does
not publish WTD, build the public site, or own WTD reingest; those belong to the
text repository and Text Forge tooling.

On the user side the workspace itself is two-part, and both parts live in
Obsidian: a **public workplace** — a clone of the forkable text repository
(essay content + Makefile/CI machinery, edited in Obsidian with a terminal
extension) — and a **private vault** with personal notes and `Compass.md`,
which is never published. A `make install` in the workplace can link the two,
interactively and only with explicit consent: it stores the instance URL,
agent key id and private vault path in a local `.env` and installs a terminal
profile into the vault so the interactive Compass update flow can be launched
from the vault's own Obsidian window. The workplace repository never reads or
writes anything in the private vault beyond `Compass.md`.

```mermaid
flowchart LR
		Compass["Private Compass.md<br/>local Obsidian note"]
		WTD["public WTD Markdown<br/>(reference: bongiozzo/whattodo)"]
		Forge["Text Forge<br/>editing, publishing, Hindsight projection"]
		Skill["shared-goals skill<br/>Hermes client connector"]
		API["Shared Goals instance<br/>agent REST API"]
		PRD["Shared Goals PRD<br/>product source of truth"]

		WTD --> Forge
		Forge --> Memory["Hindsight projection"]
		Memory -. optional recall .-> Skill
		Compass --> Skill
		Skill --> API
		PRD --> Skill
		PRD --> API
```

## Shared Goals Platform

Shared Goals is an open platform for social architects: people who commit time
to shared purposes and multiply joy and Social Capital worldwide.

This repository includes skills that let an AI companion operate within that
platform model: define goals, contracts, commits, and daily direction.

The product philosophy, including no comparison pressure and no leaderboards,
is described in the [Shared Goals PRD](https://github.com/shared-goals/prd).

## Four Dimensions

Every Commit carries a `dimension_tag`:

| Tag | Meaning |
|-----|---------|
| `faith` | Acting in uncertainty toward a meaningful path |
| `will` | Obligations, contracts, routine |
| `feeling` | Creativity, hobbies, subjective experience |
| `mind` | Analysis, knowledge, cognitive work |

Hunger-first principle: the dimension least fed recently gets attention first.

## Daily Compass

Daily Compass uses area status payloads to project the day across dimensions.
When the platform supplies `dimension_order`, Compass uses it; otherwise it uses the fallback order. Local areas can report `[TBD]` when they have no data.

The invariants the implementation must keep — immutable evidence, read-only
memory, stateless model calls, platform-owned hunger order — are recorded in
[docs/daily-compass-design.md](daily-compass-design.md).

## Updating Compass.md: details

**What the routine does.** `Compass.md` is the note in the vault named by
`OBSIDIAN_VAULT_PATH`, or `~/Compass.md`.

- A ticked line under a goal starts the Commit flow. One table shows what is
  ticked and the next steps; the routine asks for the minutes and a happy
  moment, and then whether to create the Commit. Nothing is sent without the
  person's yes. A no stops the whole routine and leaves Compass.md as it is:
  change the lines and run `sg` again.
- A line a person types under a goal is offered as a planning Commit (an
  addition to the goal's next steps). A declined line moves to
  `# Quick Tasks` and is never dropped.
- A draft that a member's agent wrote for one of the owner's goals is
  offered, one by one, for publication to the member.

**Sections of Compass.md.** The routine writes two top-level sections,
creates a third when a note is first written, and keeps everything else in
the note as it is:

| Section | Content |
|---|---|
| `# Shared Goals` | The owner's goals, one `##` heading per dimension, each goal with its next steps and published Instructions. |
| `# Shared Goals requests` | While drafts exist: one `## <username>` group per member, each draft as a goal line with the draft indented under it. The section goes away when no draft is left. |
| `# Quick Tasks` | The declined lines. The section is created when a note is first written. |

A person's own sections are level-1 headings too (`# TODO`): a section
written with `##` directly under a generated section reads as part of it.

## Area Skill Pattern

An area skill typically has:

1. `SKILL.md` with area instructions and `## Area signal`
2. `scripts/daily-<area>-status.py` boundary script that emits strict JSON
3. optional local config in `references/` files (gitignored)

## Personal Configuration Safety

Any personal area mapping/configuration belongs in `references/` files under local skills.
These files must stay out of git.

Example schema:

```yaml
name: Example Area
dimensions: [faith, will]
skill: example-area
status: active
notes: ""
```

