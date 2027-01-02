# Agent Instructions — PGVectorRAGIndexer

Shared, agent-agnostic procedures live in `.claude/skills/` as plain
Markdown + shell. Follow them exactly; do not improvise a parallel process.

## Cutting a release

When asked to release a new version, follow
**`.claude/skills/cut-release/SKILL.md`** end to end. It covers preflight
(`scripts/preflight.sh`), the extra-docs sweep, `./release.sh -y <bump>`,
watching CI, downloading the MSI to the signing folder, the hard stop while
the user signs, uploading the signed MSI, committing the `docs/internal`
side-effect, and the final website/asset verification
(`scripts/verify_release.sh`). The two STOP points in that file are
mandatory.

## Getting changes into main

GitHub refuses a plain `git push` to main. Code needs a pull request reviewed by
OpenAI and Gemini, then `python3 scripts/check_reviews.py --passed <number>`.
Commits with documents only: `python3 scripts/check_reviews.py --push`.

## Changing how documents are read

- One change of behaviour per pull request, applied only to the files that
  need it. Put it behind a check of the actual defect (shadow, grain, angle),
  or read the file without it as well and keep the better result.
- Add the new kind of picture to `tests/test_ocr_benchmark.py`, and never lower
  a number there just to get green. Other files go to
  `tests/test_messy_documents.py`.
- Have OpenAI and Gemini review it (phase 1 of the release procedure).

## Module-specific instructions

Read the local file before editing that directory — each covers gotchas
that don't fit here:

- `windows_installer/AGENTS.md` — installer API/build gotchas
- `desktop_app/AGENTS.md` — the repo-root import ban

## Durable architecture decisions

Before proposing changes to retrieval/search architecture, check
`docs/internal/` (private repo, see below) for settled decisions with
named rejected alternatives — don't re-propose something already tried:

- `SEARCH_RETRIEVAL_DECISION_SUMMARY_V0.md` — parent-child staging,
  keyword staged-not-fused (RRF fusion and native `ts_rank` both
  rejected).
- `SEMANTIC_POOL_AUTOSIZING_DECISION_V0.md` — rescue pool sizing
  (score-cutoff/adaptive-k and an uncapped pool both rejected).

## Repo facts agents commonly need

- `docs/internal/` is a separate private git repo — commit/push it
  independently; never assume the main repo's push covered it.
- The desktop app (`desktop_app/`) must not import repo-root modules
  (it is bundled separately).
- Test suite: exclude `tests/test_upload_endpoint.py`, `tests/test_web_ui.py`,
  `tests/test_web_ui_integration.py` (they hang). DB-dependent tests need
  `pytest.mark.database` or the `db_manager`/`setup_test_database` fixtures.
- Closed security findings live in `docs/SECURITY_AUDIT_LOG.md`. Read it
  before reporting a credential leak — commit `da0bc18`'s message claims a
  Neon password and Stripe webhook secret need rotating, but the committed
  values were literal `REDACTED` placeholders. That message has already
  triggered one false alarm; the log has the re-verification commands.
