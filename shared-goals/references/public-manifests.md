# Public manifests — architecture notes

Status: implemented and live (instance deployed, endpoints active;
`text-forge install` published). Records the DECIDED shape and the
alternatives already rejected, so platform work does not re-litigate them.

## Decided model

- Bond = one nullable instance column: `users.public_repo` (URL of the
  author's text repo). NULL = no public manifest — the null-ness IS the flag;
  no separate boolean.
- Writes are agent-mediated API calls with the member's agent key
  (`PATCH /api/v1/me {public_repo}`); reads: `GET /api/v1/me`, public listing
  `GET /api/v1/texts` returning ONLY username / display_name / public_repo
  for users with a non-null repo.
- Registration is platform membership, not git ancestry: any repo (forked,
  templated, standalone) joins by setting the field. Fork vs fresh repo is
  irrelevant to the platform.
- One public manifest per user (the manifest philosophy). Multiple texts → a
  separate `manifests` table, only when a real need appears.
- Layer triangle: text-forge defines the repo SHAPE (mkdocs structure, nav,
  ingest mechanics); the instance stores the POINTER; this skill/agents run
  the MECHANICS (register, ingest, update). The coupling is exactly one field
  plus the shape convention.

## Distribution: frozen facades, living core

- Everything shipped INTO an author's repo must be a thin facade that never
  needs updating: publish.yml calling the text-forge reusable workflow by a
  moving major tag (`@v1`), a thin Makefile delegating to the pip package.
  Living logic stays in versioned artifacts — pip releases, workflow major
  tags, skill `git pull`. Machinery updates must never require a merge or
  conflict resolution in an author repo.
- Doors all converge to the identical repo state (ONE install implementation
  behind all): a template repo for new authors; a bootstrap install script
  fetched over HTTPS for existing repos (GitHub templates are CREATION-TIME
  only — they cannot be applied to an existing repo, which is why the
  installer door exists); an Obsidian extension later as a UI facade over
  the same CLI. The install script is readable-before-running by convention
  (versioned URL, no sudo).
- Graceful degradation is a standing product requirement: install-only value
  (site + EPUB, no platform, no Hermes) → registered value (platform listing)
  → agent value (connector targets). Each level adds, none obligates.

## Rejected alternatives — do not re-propose

- Git-file registries (per-repo attribute yaml + community index repo): a
  second source of truth duplicating the live platform DB. Platform data that
  changes at runtime and is queried belongs in the instance DB; git owns
  content and build config only. Always read the live instance schema
  (models.py, app.py) before proposing new platform data structures.
- Fork as the bond or the primary door: drags the origin's full history into
  the coauthor's log, forces deletion of foreign content, and leaves merge
  pain for non-programmers. Legacy door at most.
- Template snapshot carrying updatable machinery: a template copy has NO
  merge base, so updates degrade into manual conflict resolution. Frozen
  facades remove the need for a merge base entirely.
- A platform that bypasses git (git-less editor publishing): rejected by the
  owner — git is the journal (chapter dates come from git history) and GitHub
  gives free publishing and CI; the platform augments the author's git repo,
  never replaces it.

## Implementation notes (applied as written)

- Migration: follow the existing startup-migration pattern in `create_app`
  (`_ensure_commit_schema` — same approach for the users column: PRAGMA
  table_info check + ALTER TABLE ADD COLUMN); a service restart applies it,
  back up the SQLite file first.
- New endpoints keep the existing auth contract: missing/deactivated key →
  401, never 422. `GET /api/v1/texts` stays behind the agent key (owner
  decision: no unauthenticated reads, same as the closed public /goals
  listing); only whitelisted fields, pinned by a test that no other user
  fields leak. Anonymous consumption arrives with a cached vitrine page —
  a separate later decision.
- `text-forge install` is dry-run by default (the preview-first / APPLY
  culture); file classes: GENERATED (installer-owned, overwritten on
  update), SEED (written only if absent), NEVER TOUCH (author content, nav).
- Deploy gate inside the reusable workflow: deploy only from
  `github.event.repository.default_branch`, so pre-flight branches build
  artifacts without touching production Pages.
