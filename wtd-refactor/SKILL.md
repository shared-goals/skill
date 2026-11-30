---
name: wtd-refactor
description: Review WTD for meaning-preserving cuts and links.
version: 0.1.0
author: Shared Goals contributors
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [wtd, editing, semantic-dedup, links]
    related_skills: [wtd-content-analyze, wtd-text-verify]
---

# WTD Refactor — pilot draft

Find where «Что мне делать?» can become shorter or better connected without losing an idea, a qualification, a voice, or the force of an image. Produce editorial findings, not replacement prose or changes to the Text.

## When to use

- «Где эта глава повторяет уже сказанное?» — choose one chapter or section; compare it against the rest of the Text.
- «Где лучше раскрыть этот смысл и откуда сослаться?» — review an idea from a supplied passage and identify a useful destination.
- «Что потерялось после сокращения?» — review a supplied before/after range, including links and anchors.
- Do not use for proofreading, external fact-checking of outside sources, or comparing material from outside the Text against it (that is `wtd-content-analyze`).

## Prerequisites

Use a local WTD checkout supplied by the user or available as the working repository (a public WTD repo clone, e.g. the reference repository named in the README). Record the commit (`git rev-parse HEAD`; on a dirty tree, use and label that tree) and do not pull, reset, or switch revisions as part of the review. Work from that snapshot for all evidence. No embedding endpoint or Hindsight access is required for the pilot.

## Procedure

1. **Set the scope.** Name the snapshot recorded above and list any exclusions in the report. Generated summaries and generated book notes are not first-pass duplicate candidates. Quoted and separately credited passages are read for context: do not treat one co-author's voice, a quotation, or an intentional recap as expendable repetition. For a before/after review, use both named revisions and record which revision supplies each citation.
2. **Read the passage in context.** Note what each relevant block does: makes a claim, qualifies it, provides an example, carries an image, or makes a transition. For internal compression, look for adjacent blocks doing the same work. Keep a restatement that changes the reader's footing; when a setup and a payoff both state the same conclusion, test shortening the setup before cutting the payoff. For a chapter still being written, identify its through-line and the scenes that carry it before proposing cuts; recommend the next section or transition to develop, not a cleanup of every placeholder.
3. **Search for related passages.** Use `search_files` across the Markdown sources with distinctive phrases, synonyms, and known anchors. Inspect outgoing links and search for references to a proposed destination. Use the existing `text-forge` inventory for section addresses if available; do not duplicate its parser. If a Hindsight projection of the Text is configured (see `wtd-content-analyze` for the recall setup), a scoped recall or semantic sweep may suggest cross-chapter pairs that text search missed. Open every candidate with `read_file`. Neither similarity scores nor memory summaries are evidence. If only targeted search ran, report that limitation; do not claim an exhaustive corpus sweep.
4. **Make the trade-off explicit.** State the shared claim and what each passage adds. Ask what the reader loses after the cut and whether the shortened passage still makes sense without opening a link. Recommend one action: **compress here**, **link to a fuller explanation**, **gather a scattered explanation**, or **keep**. Reject topical matches without a shared claim. A center of meaning is where a specific reader question is answered best, not necessarily the most-linked passage. Read the destination against the promise made by the link text: a resolving anchor can still answer the wrong question. Prefer a precise existing anchor and avoid duplicating a nearby equivalent link. If a target section is still in draft, distinguish a verified source anchor from a stable public destination and say when to add the link. Label new anchors as proposals.
5. **For before/after, check preservation.** Use `text-forge` section diff if available, then read both texts. Check claims, qualifications, attribution, examples, transitions, and the ending. Check both outgoing and incoming links for affected anchors. Report losses, intentional trade-offs, and unverifiable cases separately.
6. **Return a short read-only report.** Name the snapshot, scope, and search method. For each actionable finding give the source `path:line` or `path#anchor`, a short verbatim excerpt, what to change, and what to preserve. For cross-section findings include evidence from both places and the verified destination, if any. Include a protected recurrence when it illustrates a meaningful trade-off. No finding is a valid result. Do not edit chapters, add links, store verdicts in memory, or publish anything.

## Pitfalls

- One topic does not imply one claim. A definition, practical example, and personal account may each need their own place.
- Do not shorten away an explicit qualification or a deliberate change in perspective. Do not replace the part that makes a paragraph understandable with a link.
- In the report, call the people who write into the Text co-authors; identify them by the anchor handles already used in the source, never by a rank invented from context.
- Count links only as navigation evidence, not as authority. A reference should give the reader something specific to gain.
- Mental models, `reflect`, dictionary maintenance, and an automated full-corpus sweep are not prerequisites for this draft.

## Verification

Before returning the report, verify that each excerpt appears in the stated snapshot, each link destination resolves to the stated section, and each recommendation names what must survive. For a pilot, try to distinguish a worthwhile compression, a worthwhile link, and a reason to leave a recurrence alone. Do not manufacture one of each if the evidence does not support it.
