# Changelog

## 0.18.4 — 2027-01-02

- Ship testability calibration corpus v3 with corrected faithful statements and a narrowed-prohibition negative case; expected labels are unchanged.
- The shipped rubric was accepted on v2 and has not yet been run on v3. New candidates must not treat adding stdout as a permitted normalization.

## 0.18.3 — 2027-01-01

- Give installed scripts PEP 723 dependencies and run them with `uv run --script`.
- Pin sc-decidr 0.6.5 for rendered clients and self-contained judge/report scripts.

## 0.18.2 — 2027-01-01

- Remove the unused agent-run attestation functions, schema and instructions. An upgrade deletes the installed schema.

## 0.18.1 — 2026-12-27

- Send plan-anchor judge, fixture, dedupe, and rubric requests in bounded batches.

## 0.18.0 — 2026-12-27

- Use sc-decidr 0.6.4 shared judging and common result tables. Existing 0.17.1 runs are copied from plan-anchor-specific tables into the common tables when opened; the old tables stay, and older installs do not see new runs.
- Use the shared client for JSON validation, depth limits and secret redaction. NaN, over-deep JSON and lone surrogates are refused. Malformed exclusion and extra-question lines now report the shared parser’s error text, with line and column details.

## 0.17.3 — 2026-12-27

- Remove unused script code and consolidate tracker, CLI, and record helpers.
- Shape reports no longer reduce fenced code or report reduction size.

## 0.17.2 — 2026-12-27

- Share settings validation between the installer and the installed script, report errors from every rendering stage, and render announcement dates on Windows.

## 0.17.1 — 2026-12-26

- Update the installed guide to show how to install sc-decidr 0.6.3 or later, below 0.7, from PyPI.

## 0.17.0 — 2026-12-25

- Results live in the sc-decidr session database, not in files. Every live `judge`, `batch`, `bead-batch`, `tournament`, `trace`, `rubric`, `add --rubric`, `dedupe --jev` and `check-fixtures` records its run and verdicts in three append-only tables (`plan_anchor_runs`, `plan_anchor_results`, `plan_anchor_result_sessions`), one database per computer for every repository and phase. The command of a run is the `mode` of the wheel's `runs` row. Jev's answers, the request and the answering model stay in the wheel's session rows and are read through `session_id`. No `anchor-runs/` file, `tournament-<run>.jsonl`, `trace-<UTC>.json` or `results.jsonl` is written, and old files are not read. Dry and fixture runs are not recorded.
- `report --run`, `diff --prev/--next`, `tournament --results` and `change_report.py --trace` take a run_id. `coverage` takes `--project` (required, one or more phases) and `--repo` (default: every repository with a run in those phases); items are named `<repo>/<phase>/<item>` when more than one is read. With `--anchors`, a file that has exclusions is refused when it has no `plan` and several phases are read, or when `--repo` does not limit the runs to one repository. `change_report.py` refuses an `anchors.json` without `plan` when the folder name is not a phase with runs. `change_report.py` needs `--repo` only when several repositories have runs in a phase of that name.
- Removed: `judge --out`, `--run-dir` and `--run-name` (all commands), `coverage --runs`, `agent-preflight --run-dir`, `trace --out-dir`, the errors `TRACE.INVALID` and `TOURNAMENT.OUT_EXISTS`, and the gate agents' `run` input and `reused_run` output.
- Every run row carries the repository and project the wheel stores. The repository is the one `--repository-root` names. The project is the `plan` of `anchors.json`, else the sc-decidr configuration; a live command with neither exits 2 with the wheel's `config.missing_project` before anything is sent.
- Every `--dry-run` shows the requests on stdout: `batch` and `bead-batch` in the `request` field of each line, `tournament` in `data.requests`, which was a count.
- `batch` and `bead-batch` print their result lines after every call has finished. While calls finish they show `n of N done` on stderr when it is a terminal; a piped stderr carries only the error envelope, as before. An interrupted command records a canceled run without verdicts and exits 130.
- `trace --source` reads each repository through Raptor into a temporary folder and records the repository, not the index file. The trace document is saved beside its report as `<name>/sources/trace.json`; `anchor-cleanup-proposer` reads it there.
- Requires sc-decidr 0.6.3 or newer, below 0.7: 0.6.2 can wait indefinitely for an unanswered keychain prompt. The installer refuses a missing or unsupported wheel and renders `decidr_client.py` from the wheel's own template; the committed client and result schema are gone. Every `jev_judge.py` command needs the wheel and returns `DEPENDENCY.SC_DECIDR` without it; `--help` works without it.
- Triage answers in an `--answers-file` are checked with their questions; a malformed one is refused with `DECIDR.RESPONSE_INVALID`.
- `scripts/build-examples.py` replays the recorded answers from a server on 127.0.0.1 through a scratch session database; `pages.yml` installs the wheel for it.

## 0.16.6 — 2026-12-26

- Pin sc-decidr 0.6.0 and regenerate the shared client.

## 0.16.5 — 2026-12-25

- Pin sc-decidr 0.5.3 and regenerate the shared client.

## 0.16.4 — 2026-12-25

- Persist explicit anchor kind updates for legacy and missing kinds.

## 0.16.3 — 2026-12-25

- Require sc-compose 1.10.1 or newer and use its factory and error-value API during installation.

## 0.16.2 — 2026-11-28

- Record cleanup ends conflicts and duplicates in deletions. "never by automatic cut" is removed from `references/record-cleanup.md` and `references/record-trace.md`. Every red cell and duplicate ends in a proposal that deletes text; a proposer disputing Jev's class still emits the default deletion (duplicate: delete one copy by home order, `keeps` = the other; conflict: cut the conflicting clause) with the new proposal field `disputed` (`{reason, quotes}`, both statements quoted exactly, only deleting changes), shown as "Disputed by proposer" on its panel so the owner can refuse it. `not_proposed` entries take a required `cause`, `failed` (proposer failed or timed out) or `not_served` (outside the served statements), and no longer cover a red cell or duplicate.
- `change_report.py --proposals`: a conflict cell or duplicate is covered only by a proposal naming it that deletes text from its record (a statement delete, a record delete or a cut); the tab header shows "Conflicts N → deletions n" and "Duplicate pairs N → deletions n" with disputed counts (`data.deletions`). A `dropped` entry may list `cells`, `duplicates` and `into`; when the absorbing proposal (`into`, else the number in `reason`) does not name them, the non-draft render exits `PROPOSALS.DROPPED_UNABSORBED` naming the dropped proposal and the missing keys (`data.dropped_unabsorbed`; listed on a `--draft` page).
- A record no anchor covers is not a finding by itself: it needs no anchor and no code citation, and is proposed for deletion only when duplicated, conflicting with an anchor, or wrong (Levels row, `record-trace.md` Interpretation, the proposer). `change_report.py` no longer lists such records as uncovered and no longer refuses an aggressive `keep_with_reason` for one without `code` or an owner quote.
- Installation and troubleshooting: the keyring account comes from `USER` (or `USERNAME` on Windows). Environments without either variable (launchd agents, cron jobs, `env -i`, some containers) skip the platform credential store without an error; set `USER` there or use `.env` or `TYPESAFE_API_KEY` (from #178, folded in so 0.16.2 is one release).

## 0.16.1 — 2026-11-27

- Record cleanup is agent-driven, with evidence. `jev_judge.py trace` records, for every statement of a record in a red or yellow cell or a duplicate, where its text first appeared (`records[].provenance`: commit, date and summary from `git log -S`, run with argument lists and no shell, in the `--source` repository or the checkout holding `--repository-root`; null with a reason when there is no repository or no match; `--no-provenance` skips it; `--history <checkout>` names the repository for `--index` records). The `anchor-cleanup-proposer` stays read-only (Read, Grep and Glob on every harness; it runs nothing and nothing installs a hook). It takes `repositories` (code checkouts, for code citations) and, for every red cell, yellow cell and duplicate of its slice, returns one annotation in `data.annotations`, beside `data.proposals` and `data.not_proposed`: the offending clauses, what is wrong, the remedy its proposal makes, `jev_disputed`, `provenance` copied from the trace, `stale` (which side is stale and why, its own judgement) or `no_provenance` (the trace's reason). `source.commit` may cite the provenance commit. The proposer is 7.6 KB.
- Annotations merge in `change_report.py --trace --annotations A`, not in the trace, so showing them needs no live re-trace; `trace --annotations` (0.15.0) is removed, leaving one path. Cells are named by `record` and `anchor`, duplicates by `duplicate` (`<item>/<partner>/<statement_index>`), merged into exceeds and conflicts cells and duplicate and possible overlap statements, as `author: anchor-cleanup-proposer`; a bad file is `ANNOTATIONS.INVALID`. Cell and duplicate panels show the trace's provenance and the proposer's stale side.
- `references/record-cleanup.md`: the owner gives the level as an argument (`--aggressive`, `--standard`, `--conservative` or `level=<level>`) or answers once when asked, with `standard` offered; the lead never picks one, and the proposals file requires `level`. Proposers get slices of about 10 items. Every red cell, yellow cell, duplicate and unanchored record ends in a proposal or a `not_proposed` entry with its `items`. A harmonization step after the proposers return and before the owner review reconciles every proposal touching the same record or statement to one outcome, recording merged and dropped proposals in `dropped` and the reconciled set in `harmonized_with`. Before the owner sees the report, no item lacks an annotation with history, no item lacks a proposal, and no two proposals disagree. The owner's reply and per-panel decisions are written to `approvals` and committed with the wave. Repair applies only the approved changes; schema and anchor fixes never change statement text; quality fixes change wording only in the wave's modified records, add no statement and are listed before → after in the PR body; any other edit is a proposal for the next wave. The PR body gives before → after counts and says when a wave removes nothing. During cleanup, duplicates go through proposals and approval (`references/record-trace.md` says so too). A proposed anchor is added only if the owner approves its text; approving the proposal deletes the excess now.
- `change_report.py --trace`: `data.unannotated_cells` lists the red cells, yellow cells and duplicates with no annotation carrying history (linked on the Proposed fixes tab; the build is not refused). With `--proposals`: `data.uncovered` lists items with neither a proposal nor a `not_proposed` entry; `dropped` and the owner's reply are shown; each panel links its records and, under "Clears", the cells and duplicates it names; shows the other proposals changing the same records, "Harmonized with", the owner's decision, `keeps` and `source.commit`; and a proposed anchor's panel says what approval means. Cell panels and Duplicates rows show "Proposals: N". `data.warnings` and the affected panels flag two proposals that disagree (one deletes a statement another keeps, or the record another cites as its source of truth). Totals count exceeds cells ("Exceeds" row, "exceeds cleared x of N"), a cell several proposals claim counting once. At `aggressive`, `keep_with_reason` for an unanchored record is refused without `code` or an owner quote. The Duplicates tab adds "Possible duplicates" (no badge, no effect on `duplicates_pass`; a proposal may cite one) and numbers statements from 1 on the page. `--guidance-url` sets the Correcting duplicates link. The page subtitle names the anchor-cleanup-proposer as the source of annotation text.
- `trace` records `anchors_path` and every `index` path relative to `--repository-root` when they are inside it, so traces and their Copy JSON carry no build-machine paths.
- `SKILL.md`: the record-cleanup row takes the level arguments.
- `change_report.py --proposals` exits `PROPOSALS.NOT_READY` (the page is still written, with a banner) while an item lacks an annotation or a proposal, or two proposals disagree; `--draft` renders it for the lead's review, and the owner gets only a report that renders without it. `source.quote` must be copied exactly from an anchor's `quote`, or the file is `PROPOSALS.INVALID`: git provenance is never the owner's words. `change_report.py --verify-repair --proposals P --before B --after A [--quality-edits Q]` checks a wave's repair against the recorded approvals (`REPAIR.UNAPPROVED`, `REPAIR.NO_APPROVALS`); the wave's finish condition requires it. "Correcting duplicates" gives one order: the home rules decide where an obligation lives; provenance only shows which wording is stale when two copies differ in meaning, a conflict for the owner.
- Reports: add `references/html-reporting-guidelines.md`, the one shared text for every HTML report (change, trace and record-cleanup reports): saved in `reports_dir`, a new `.sc/plan-anchor/settings.yaml` key (default `site/reports/plan-anchor`; `plan_anchor_settings.py set reports_dir`, kept by the installer and `anchor_tracker.py write`, `SETTINGS.INVALID_REPORTS_DIR`); sources saved beside the page in `<name>/sources/` (`data.sources`); non-intersecting names `YYYYMMDD-HHMMSS-<kind>-<subject>` (`-2`, `-3` on a clash); the agent adds `data.index_entry` to `<reports_dir>/index.html` newest first, unless the deploy builds the index; and the shared wording. `change_report.py` takes `--out` and `--name` defaults from it, and stays standard-library only: with no settings file, or without PyYAML to read one, it uses the default folder (warned). `change-report.md`, `record-trace.md` and `record-cleanup.md` point to it. Shared strings made consistent: proposal panels' copy button is "Copy Context" (was "Copy panel text"); agent text is labelled "written by the anchor-cleanup-proposer agent, not Jev" (was "anchor-cleanup-proposer text, not Jev" / "reviewer text, not Jev"); the owner's words are "Owner said: “...”" on every panel (was "Owner: “...”" on trace cell and proposal panels); both footers say where the sources are saved.
- `scripts/build-examples.py` passes `inputs/annotations.json` to `change_report.py --annotations` when it exists and renders with `--draft`, takes `--inputs DIR`, reads real git provenance for the example from the records' repository at the commit in `inputs/source.json` (`--records-checkout DIR`, else a cached full clone; every statement must match the files at that commit; `--no-provenance` builds offline; `pages.yml` caches the clone), copies the inputs into the scratch root (relative paths in the trace) and writes the rendered `record-trace.md` beside the report as the Correcting duplicates link target. The example's annotations are pending.

## 0.16.0 — 2026-11-27

- Add the record-cleanup workflow (`references/record-cleanup.md`): preflight on validated anchors and Raptor-compliant records; diagnose with `trace` and background proposers (at most 4 at once, 600 s each) while the owner reviews; an owner-approved "Proposed fixes" tab; repair per wave by background agents (Raptor schema, anchors, and judge-jev quality on modified records handed to judge-jev's fix workflow, never a stop); one `/sc-gh-stack` PR per wave, planned up front. `SKILL.md` gains its row and a description clause for trace, duplicates and record cleanup; its Raptor check names record cleanup; `references/record-trace.md` points to it.
- Cleanup levels `aggressive`, `standard` (default) and `conservative` set how excess beyond an anchor and records no anchor covers are treated; duplicates are deleted and conflicts resolved at every level. Deletion is the default; rewording is allowed rarely, with a stated justification. A conflict is resolved by a stated resolution (cut, reconcile, or a proposed anchor) with its source of truth, not by an automatic cut. "Interpretation" in `references/record-trace.md` follows the levels.
- Add the read-only `anchor-cleanup-proposer` agent (Claude `sonnet`, Codex `luna`, Cursor `composer`, background): given a trace slice, the level and a correlation id, it returns proposals JSON and edits nothing. It runs no scripts, so it is launched without the runner envelope; it stays registered with a version.
- `change_report.py --trace T --proposals P` adds a third tab, "Proposed fixes": the cleanup level, the reply line ("Reply e.g.: approve 1-5, reject 6, change 7 to: <text>"), the totals if all are approved (records, statements, duplicates and conflicts before and after, computed from the trace), slices listed as not proposed, and one numbered panel per proposal (wave, kind, records, change, flagged rewording, justification, source of truth, expected improvement) with a copy icon that copies the panel as plain text. A proposals file that breaks the small schema (`plan-anchoring/record-cleanup-proposals/1`) is refused with `PROPOSALS.INVALID` and every problem listed: an unknown level, a rewording without `reword_justification`, a `resolve_conflict` without a resolution, a keep of an anchor-covered record without a code citation or at `aggressive`. Without `--proposals` the tab says there are no proposals yet. `templates/trace-panel.xhtml.j2` makes Copy JSON optional.
- Shipped skill text names no repository as an example: "Correcting duplicates" rule 1 is general, and example ids are generic.

## 0.15.0 — 2026-11-26

- Add `jev_judge.py trace` (from #157): judge REQ/ADR/NFR records against locked anchors with four Jev questions per cell, classify each cell (serves, related, exceeds, conflicts, none) in the script, and write `trace-<UTC>.json` with summary counts and optional reviewer annotations labelled as not Jev's. Records are read only through Raptor (`--source` runs Raptor's importer, `--index` takes a saved Raptor index, `--ids` restricts them); obligation statements are Raptor's, never extracted from text. Raptor is a dependency of `trace` only. `change_report.py --trace` renders the report (`templates/trace-report.html.j2`, `templates/trace-panel.xhtml.j2`); `references/record-trace.md`.
- `trace` finds record overlap (`--overlap`, default on; `--no-overlap` skips it): for each pair of records sharing an anchor column (cells not `none`), one Jev request per item asks, per statement of each partner, whether the item already states it. The script classifies the answers (`--duplicate-threshold` 0.6, `--possible-threshold` 0.4); the trace gains `overlap` (duplicates carry `action: "correct"`), `summary.per_record` (`statements_restated`, `statements_total`) and `summary.fully_restated`; `data` gains `duplicates_pass` and `duplicates_to_correct`. The report page gets two tabs: "Anchors × Records" (the grid, opened first) and "Duplicates" (duplicated statements by record pair, each opening a side panel with both records' statements, then the fully-restated records as the deletion candidates; records not covered by any anchor are listed on the grid tab for information only), whose label shows a red "(!)" badge with the count when there is a duplicate. `references/record-trace.md` gains "Correcting duplicates": the rules the agent applies to remove every duplicate.
- `trace --dry-run` shows the requests on stdout and writes nothing; `trace` has no request-size cap (`--max-request-bytes` removed, as for the other commands in 0.14.0).

## 0.14.0 — 2026-11-26

- Remove the request-size limits: the planning gate's 24,000-byte and 24,000-character caps, `PLAN.TOO_LARGE`, the code-reduction loop that fitted a bead to them, the development gate's truncation and context halving, the batch and rubric pre-flight size checks, and the `--max-item-chars`, `--max-request-bytes`, `--min-item-chars` and `judge --max-code-lines` flags. A provider's context-size error is returned as the provider's error.
- Drop the record trim's deleted references from the shipped prompts and references.
- `coverage` no longer skips run files marked `dry_run`: dry runs write no run files (REQ-PA-0083), so the skip only served old files.

## 0.13.1 — 2026-11-25

- Re-render the plan-anchor client from sc-decidr 0.4.1 (Jev requests use `jev-latest`) and update its pinned wheel version.

## 0.13.0 — 2026-11-23

- Re-render the plan-anchor client from sc-decidr 0.4.0 and update its pinned wheel version.

## 0.12.17 — 2026-11-22

- Re-render and pin the plan-anchor client to sc-decidr 0.3.6, including its thread-safe lazy logger.

## 0.12.16 — 2026-11-21

- Adopt the shared sc-decidr 0.3.0 client and returned wheel results; use its native batch callbacks and cancellation.
- Keep offline fixture preparation in the consumer and remove the Python batch executor.
- Complete the Phase I consumer migration to sc-decidr 0.3.3: derive the developer wheel install from the client template's CI pin and distinguish an absent Linux Secret Service from a keyring error when the service is available.
## 0.12.15 — 2026-11-18

- Document the sc-compose CLI install, complete test dependencies, tracker bootstrap, and lock-based uninstall for every harness.
- Bound settings Git commands and return typed discovery failures or ignore-check diagnostics on timeout.
- Explain how to select anchors when check-fixtures is called without --id or --all.

## 0.12.14 — 2026-11-18

- Upgrade the generated shared client and supported wheel environment to the published sc-decidr/sitr 0.2.9 release without changing client behavior.
- Install the exact pinned sc-decidr wheel from PyPI in CI instead of a prerelease GitHub tag.

## 0.12.13 — 2026-11-18

- Bound and isolate CI child processes, return typed timeout failures, and remove unused imports from rendered scripts.

## 0.12.12 — 2026-11-18

- Re-render the shared client from sc-decidr 0.2.8 and stop fixture batch jobs after authentication or policy errors.

## 0.12.11 — 2026-11-18

- Keep tournament `--results` compatible with legacy `plan-anchor/jev-batch-result/1` logs without `sends`; current results use the shared `jev-batch-result/1` record and include `sends`.
- Preserve the first non-cancellation batch error unchanged in the stderr summary, and correct batch ordering, retry, response-size and error-code documentation.
- Correct the sc-decidr version-source and fixture-validation evidence citations.

## 0.12.10 — 2026-11-18

- Correct the review agent’s invalid response error code and bound test child processes.

## 0.12.9 — 2026-11-18

- Use sc-decidr's shared default TypeSafe keyring entry for every decision call. The legacy `plan-anchor` / `typesafe-api-key` credential is no longer read; migrate it to service `TYPESAFE_API_KEY` and the current OS account, or supply `TYPESAFE_API_KEY` through the process environment or repository `.env`.
- Add a real installed-wheel regression proving `.env` then process-environment precedence with platform keyring access trapped.

## 0.12.8 — 2026-11-17

- Render the sc-decidr 0.2.7 shared client, use typed answers and shared batch, consent, error and cancellation records, and remove plan-anchor duplicates.

## 0.12.7

- Update transport error references to the shared client codes.

## 0.12.6

- Adopt the sc-decidr 0.2.5 consumer template and preserve plan-anchor context-overflow shortening with shared error codes.

## 0.12.5

- Adopt the sc-decidr 0.2.4 generated client and its shared ClientError for wheel and local errors; remove local conversions and action overrides, preserving Rust messages and context-shortening state.

## 0.12.4 — 2026-11-16

- Render the shared client from sc-decidr 0.2.3 and use its error adapters and streaming result helpers, removing duplicated wheel-facing logic.
- Preserve plan-anchor auth redaction, domain validation and durable logging while taking send counts and retryability from the wheel.
- Use the generated client version as the single CI wheel pin, including Windows unit runners, and update controlled overflow fixtures to the released result shape.

## 0.12.3 — 2026-11-16

- Flush each completed live batch result immediately, preserving request correlation and input-ordered returned results even when callbacks finish out of order.
- Report shared-client configuration, logging and invalid-result failures with matching error codes and corrective actions.

## 0.12.2 — 2026-11-16

- Render the shared client from the released sc-decidr wheel and use its recorded version in installation guidance.

## 0.12.1 — 2026-11-16

- Integrate the shared sc-decidr transport while preserving plan-anchor behavior.
- Retain Python 3.11 dependency-floor coverage and add installed-wheel live integration reports.

## 0.12.0 — 2026-11-15

- Add the shared `decidr_client.py` consumer template for sc-decidr 0.2.0:
  lazy wheel loading, model and keyring pass-through, typed category mapping,
  cancellation, batch callbacks, timeout/worker options and injected logging.
- Pin the client to sc-agent `prerelease/v0.2.0` as the concrete starting
  point for sc-agent's consumer template.
- Raise the supported Python floor to 3.11, remove the Python 3.9 CI and
  dependency-floor jobs, and allow the installer to run on later Python versions.

`VERSION` is the single source of truth: every version in shipped metadata (plugin and marketplace manifests, `SKILL.md`, each reference, each agent, each registry) equals it exactly. A PR that changes shipped content raises `VERSION`, moves every version with it, and adds a `## X.Y.Z — date` section here. `scripts/check_version_sync.py` and `tests/sc-plan-anchor/test_version_ssot.py` enforce it (see CONTRIBUTING.md).

## 0.11.2 — 2026-11-16

- Triage guide (`triage-and-iteration.md`): the opening section is now "Ask
  Jev first, edit once, then review drift". The first move on a failing cell
  is to read the default triage answers and ask Jev with `--extra-questions`
  until the cause is located, then make one edit. Both instructions already
  existed (`question-tuning.md`, section 2 of the guide) but sat behind a
  section that said to apply many small clarity changes and re-run. States the
  cost (about $10 per 100,000 queries) and the budget (a few thousand queries
  per gate run).
- Drift review never loosens: a passage is judged against every locked anchor
  that applies, a fix that would loosen is `owner_decision` and never `minor`,
  and a fix that turns a pass into a fail is reverted.
- Roles: the planner converges with Jev; the lead reviews the result for drift
  and does not send replacement wording.
- Stop condition: three consecutive failed runs of one bead, whether or not the
  failing set is the same (was: identical sets only), and the response is to
  ask Jev, not to ask the user.
- The owner reviews once, at the end, with final approval of plan, ADRs,
  requirements and anchors. The loop makes the changes, finds and corrects
  drift, and reports what changed, significant drift and conflicts resolved.
  No questions mid-loop; an unresolved cell is reported, not asked about.
- Editing requirements and ADRs is part of planning: amend them explicitly,
  never work around one.
- The change report is mandatory: a round is not finished until the user has
  been shown the HTML page, and the final message lists every ADR, REQ, NFR
  and ANC change by id in prose (`change-report.md`, triage step 7).
- Every failure list has a why column, and each `to_fix` record carries its own
  `why` (failing run, question, answer and confidence, cause) and a specific
  authority. Records are committed beside the plan, and the message announcing
  a batch of fixes carries a table of item, anchor, run, why and action.
- `SKILL.md` and `planning-review-workflow.md` say the same in their summaries.

## 0.11.1 — 2026-11-12

- Optional repository guidelines: `.sc/plan-anchor/plan-anchor-repo-guidelines.md`,
  written and committed by the repository owner beside `settings.yaml`, holds
  repository-specific notes for plan-anchor work (conflict resolution, triage,
  plan fixes, question tuning, drift review, vocabulary, pitfalls). When
  present, `SKILL.md`, the capture, tuning, planning-review and
  development-review workflows, triage, the drift review and the
  `anchor-tuning` agent read it; it supplements the approved intent, anchors
  and quotes and never overrides them, and is never sent to Jev whole
  (`references/anchor-document.md`, `references/jev-api.md`). Absent, nothing
  changes. `plan_anchor_paths.find_guidelines` finds it and
  `plan_anchor_settings.py show` reports it as `data.repo_guidelines_path`.
  The installer never creates, changes or deletes it. Example:
  `assets/examples/plan-anchor-repo-guidelines.example.md`.

## 0.11.0 — 2026-11-09

- sc-compose 1.8.0 is the minimum: `install.py` (PEP 723 header and the
  installer's version check), the skill's dependency notes and the change
  report require `>=1.8.0,<2`, and CI installs the released 1.8.0 CLI
  (`scripts/install_sc_compose_ci.py`, sha256 per platform from the release's
  `checksums.txt`). Rendered output is byte-identical to 1.7.0.
- Change report (`scripts/change_report.py`, `references/change-report.md`):
  after fast iteration and the drift review, one HTML page for the owner with
  every anchor and plan-item change of the round and its scores before and
  after (gate pass and satisfied/applicable per item, first run to last;
  statement, scope, status, fixture and exclusion changes per anchor; fixture
  checks and default versus tuned question scores), plus a JSON sidecar. Item
  text before the round is the version the first run judged (tracker history,
  or the committed item file for a Markdown plan). Rendered with the
  sc-compose two-template pattern: one strict XHTML panel per item, anchor and
  drift review (`templates/sprint-panel.xhtml.j2`, `anchor-panel.xhtml.j2`,
  `drift-panel.xhtml.j2`) and one page shell (`templates/change-report.html.j2`)
  that receives only top-level arrays and the rendered panels; Copy JSON and
  Copy Context per panel, status pills, a table of contents and dark mode.
  Reads only local files, git and the tracker; never calls Jev.
- The drift review is data, not prose: the reviewer returns JSON matching
  `assets/schemas/drift-review.schema.json` (`findings[]` with severity,
  location, what changed, authority ref and quote, suggested fix, status and
  fix note; `acceptable_choices[]`; `confirmations[]`), the planner updates
  each finding's status after fixing, and the report renders it as a table
  (`triage-and-iteration.md`, `planning-review-workflow.md`, `SKILL.md`).
- Optional `issue_url_template` in `.sc/plan-anchor/settings.yaml` (an http(s)
  URL holding `{id}`; `plan_anchor_settings.py set issue_url_template`): when
  set, tracker ids in the change report are links. Unset by default; the
  installer and `anchor_tracker.py write` keep it. A bad value is
  `SETTINGS.INVALID_ISSUE_URL`.

## 0.10.2 — 2026-11-09

- Tuning and both gates now mandate fast iteration
  (`triage-and-iteration.md`, "Iterate fast, then review drift"): the driver
  applies small clarity changes itself (plan text, anchor statement wording,
  scope, fixtures, exclusions, the tuner's authority recommendations), batches
  every fix a run found, and re-runs at once, with no user approval before
  testing and no issue-by-issue reports. Once anchors and gates pass, a
  mandatory drift review compares every changed anchor and plan passage with
  the approved intent and verbatim quotes, reverts or escalates material drift,
  and reports the findings with a summary of changes.
- Replaced "frozen, user-approved fixture or expected verdict before tuning or
  rescoping" with apply, test, then drift-review in `SKILL.md`,
  `triage-and-iteration.md`, `question-tuning.md`,
  `question-tuning-workflow.md`, `planning-review-workflow.md`,
  `capture-and-maintenance-workflow.md`, `anchor-capture.md`,
  `anchor-document.md` and the `anchor-tuning` agent. "One class of change per
  iteration" becomes one batch per run. Kept: immutable quotes, the tuner's
  frozen oracle as the only authority for a question change, never tuning to
  pass one bead, the `PLAN.TOO_LARGE` order, and the three-identical-failures
  stop; the anchor-churn stop now triggers a drift review first.

## 0.10.1 — 2026-11-07

- `install.py` (#81): an upgrade covers every harness the folder uses. Without
  `--target` the targets are the union of the lock's targets, every harness
  whose `skills/plan-anchoring/` exists (locked or not) and every `.claude/`,
  `.codex/` or `.cursor/` directory present at the destination; `claude` only
  when there is none. `--target` adds to that set and never removes from it.
  Before, `--target` defaulted to `claude`, so an unlocked install left
  `.codex/` and `.cursor/` without plan-anchoring and with no warning.
- The install JSON gains `target_reasons` (`locked`, `installed`, `present`,
  `requested`, `default` per target); `--status` gains `missing_targets`, the
  harness directories present with no install, and names them in `message`.
- The installer docstring and help, the installer `SKILL.md`, the README and
  `installation-and-troubleshooting.md` describe the new default.

## 0.10.0 — 2026-11-07

One release for the #77 (triage pointer), #79 (tournament runner) and #62
(approved rubric inputs) stack.

- `SKILL.md`: one line under "Select the workflow" points to `judge` triage
  answers and `report --run <run>` for why an anchor fails.
- `capture-and-maintenance-workflow.md` (B): tuning runs concurrently with
  gate runs; the rubric no longer reads as a precondition of `judge`.
- `rubric`: an anchor whose verdict is not `testable` carries a `next` field
  naming `judge`/`report` and anchor-tuning `triage` (`gate: testability`).
  Absent on `testable`. Add only.
- `jev_judge.py batch` (new, the low layer): reads JSONL request lines, each
  `{item, anchor, questions: [{candidate_id, questions, roles?}]}`, from stdin
  or `--input` through one parser, and writes one JSONL result line per
  (item, candidate, repeat) to stdout as soon as that line and every line
  before it have an answer. Each line carries the request id, run id, request
  digest, raw response, answers with probabilities, verdict, leaning, retry
  count and attempts. Every line is also teed, unchanged and flushed, to the
  append-only log `anchor-runs/tournament-<run>.jsonl`. At most 4 parallel
  calls, one recorded retry per failed call, every line validated before the
  first call, `allow_remote_judge` checked before any live call. The library
  API is the async iterator `stream_batch`. Schemas:
  `assets/schemas/jev-batch-request.schema.json`, `jev-batch-result.schema.json`.
- `jev_judge.py bead-batch` (new, the high layer): turns item beads, an
  anchor's gate question bead and (with `--candidates`) its open child
  candidate beads into `batch` request lines; `--emit` prints them, otherwise
  they run through `batch` in-process. It only reads beads.
- `jev_judge.py tournament` (new): runs a tune tournament (frozen oracle x
  candidate bundles x repeats) through `batch`, refuses a contract-invalid
  request or a changed oracle, scores with protocol
  `plan-anchor/question-tournament/2.0.0` (lexicographic ranking, acceptance
  table, smallest accepted role-complete set; candidates tied on every key but
  complexity and id all come back as co-leaders with nothing sealed, for the
  anchor-tuning agent to choose) and writes `result_vars.json`
  for `anchor-tuning-result.md.j2`. Schemas: `assets/schemas/tune-oracle.schema.json`,
  `tune-candidates.schema.json`. The runner writes nothing to the tracker.
- `anchor-tuning` agent, tune steps 5–6: run `jev_judge.py tournament`; never
  hand-roll the tournament. `references/question-tuning.md` documents the
  tournament and both file formats; `references/jev-api.md` the commands,
  outcomes and error codes.
- Add optional repository-confined approved-intent and sealed-question inputs to `rubric`, with strict integrity checks, request provenance, and unchanged default questions and confidence rules.
- Bind context-bearing testability triage to the exact approved intent, preserving legacy requests without context.

## 0.9.2 — 2026-11-07

- `plan-anchoring/references/bead-layout.md`: the read-only rule is scoped to
  the gate agents ("All read-only for these gate agents: they never create,
  update, close or comment on beads. The planner in the main session writes
  beads as planning happens."), the wording sc-lint f4cc339c carried before
  the 0.9.1 install replaced it. `report-format.md`,
  `development-review-workflow.md` and `planning-review-workflow.md` say
  "the gate agents never write to beads" for the same rule. Docs only.

## 0.9.1 — 2026-11-05

- `report --format md` shows a failed cell's triage answers on a `Triage:`
  line under it (`owns` no (0.90), `specific` yes (0.85), ...), in question
  order, so the reader sees what `triage/rules.json` routes the cell on. A
  triage request that failed is shown as `Triage error <code>`, and extras
  dropped over the size cap are listed. `judge` records which answers are
  triage in the cell's new `triage_questions` field; run files written by
  0.9.0 have no such field and report as before. Verdicts are unchanged.

## 0.9.0 — 2026-11-04

- The planning gate ships default triage questions (`owns`, `specific`,
  `stated`, `paraphrase`, `partial`) with routing rules (`rules.json`) and a
  README of the measurements behind them, under `assets/triage/`. `judge --gate
  plan` asks them automatically for each cell that fails, in a second request
  after the verdict is decided (the gate request, and so every verdict, is the
  same with or without them; measured: adding them to the gate request moved
  near-threshold verdicts); `--no-triage-questions` skips them. The installer
  seeds them once into `.sc/plan-anchor/triage/`, which the repository owns:
  later installs never overwrite or record it, and `judge` prefers that copy
  over the shipped one. `judge --help` and `triage/README.md` describe what the
  questions are for and how to edit, add or drop one. Questions passed with
  `--extra-questions` stay in the gate request, as in 0.8.8.
- Extra-question answers are optional: a response or fixture that omits one is
  accepted (a missing gate answer or an unknown id is still refused). Over
  `--max-request-bytes`, extras are dropped and listed in
  `extra_questions_dropped` instead of the item being refused (a triage request
  that is too large is dropped the same way).
- `questions_sha256` covers the gate questions only; extras get their own
  `extra_questions_sha256`, so digests of existing runs are unchanged.

## 0.8.8 — 2026-11-04

- `exclude --from <file.jsonl>` records many exclusions in one call: one
  `{id, item, reason}` or `{id, item, remove: true}` per line, applied all or
  nothing. A bad line, a duplicate pair or an unknown anchor saves nothing,
  and the error names `file:line`. Each line behaves as the single-cell form:
  no version bump, a history event, `remove` of nothing is a no-op. `--id` and
  `--item` are no longer argparse-required; omitting them without `--from`
  returns `VALIDATION.INPUT`.
- Fix: the planning and development gate agents give each question-bead
  `show` 3 attempts (1 s, then 2 s apart) before stopping with
  `TRACKER.SHOW_FAILED`. A transient tracker failure, such as a database
  timeout, no longer aborts the gate. The error now says it failed after 3
  attempts and keeps the last error text.
- Fix: `coverage` takes the latest result per anchor and item, not the latest
  run per item, so re-running some anchors no longer drops the others'
  results. Cells taken from an earlier run are listed in
  `carried_from_earlier_run`.
- Fix: `coverage --anchors <anchors.json>` applies the record's current
  exclusions. An exclusion recorded after a run shows as `excluded` with its
  reason; one removed since is listed in `exclusion_removed_rejudge` and does
  not count as covered. Without `--anchors`, runs are read as written.
- `judge` and `check-fixtures` take `--extra-questions <file.jsonl>`
  (repeatable): consumer questions, one `{id, type, instructions, criteria}`
  per line, asked in the same request as the gate questions and recorded with
  each cell. They never gate: `decide()` ignores them, an id already in the
  set is refused, and a role mapped to one (for example by an override) is
  refused with `QUESTIONS.ROLES` before any call. The run records each file's
  path, sha256 and ids in `extra_questions`. Default questions, roles and
  verdicts are unchanged.

## 0.8.7 — 2026-11-02

- Independent triage now accepts disputed testability-rubric results with the
  exact five-role sealed rubric and an approved locked anchor. The request and
  result schemas agree with the relational validator. Testability uses
  `anchor_defect` for an unclear or bundled anchor and `question_defect` for a
  demonstrated instrument defect; planning and development keep their existing
  dispositions. Accurate failures preserve the question digest. Incomplete
  evidence stays a typed failure and cannot turn an inconclusive gate into a
  pass. Production thresholds and default question wording are unchanged.
- Strict rendered-request and result regressions cover the new gate, empty
  authority, mixed role sets, wrong dispositions/actions, tampered seals, and
  incomplete evidence across both tracker renders.

## 0.8.6 — 2026-10-25

- Live Jev authentication now resolves `TYPESAFE_API_KEY` first and, only when it is absent, retrieves the same key from the platform credential store: macOS Keychain (`plan-anchor` / `typesafe-api-key`), Windows Credential Manager (`plan-anchor:typesafe-api-key`), or Linux Secret Service (the equivalent `secret-tool lookup service plan-anchor account typesafe-api-key`). Invalid environment values fail closed rather than falling through. Values never appear in the result envelope, standard output, or diagnostics.
- The anchor record lives in the current phase folder, `docs/plans/phase-<current>/` (for example `docs/plans/phase-b/`), not the literal `doc/plan/phase-current/` (#58). `SKILL.md` sets `P` from the new `plan_dir` setting and `A="$P/anchors.json"`, and asks the user for the current phase when `plan_dir` is unset; every reference command uses `$P` (`mkdir -p "$P"`, `--run-dir "$P/anchor-runs"`, `--runs "$P/anchor-runs"`). The gate agents' `anchors_path` defaults to `<plan_dir>/anchors.json` (`VALIDATION.INPUT` when neither is given). The examples (`anchors.example.json`, `run.live.example.json`, the delegation example, anchor-document) use `docs/plans/phase-a/` beside the `docs/plans/phase-a/sprint-a1.md` sprint they cite. No shipped file names a literal folder any more.
- New settings key `plan_dir` in `.sc/plan-anchor/settings.yaml`: the current phase folder, a relative path with forward slashes and the phase id written out. `plan_anchor_settings.py set plan_dir docs/plans/phase-<id>` records it (`set` now takes `VALUE`; `allow_remote_judge` still accepts only `true` or `false`) and `show` reports `plan_dir` (null when unset). An absolute path, an empty, `.` or `..` part, a backslash or a leftover `<placeholder>` is `SETTINGS.INVALID_PLAN_DIR` in the file and `VALIDATION.INPUT` on `set`. It is written quoted, so `yes` or `2026` stays a string. `install.py` and `anchor_tracker.py write` keep it when they rewrite the file. An older install reading a file that sets `plan_dir` reports `SETTINGS.UNKNOWN_KEY`; upgrade first.
- `jev_judge.py add` takes a new record's `plan` from the name of the folder holding `--anchors` (`phase-b`) and its `intent_ref` from `intent.md` beside it. Before, they defaulted to `phase-current` and `doc/plan/phase-current/intent.md` wherever `--anchors` pointed. `--plan` and `--intent-ref` still override; existing records are unchanged.
- **Migration.** A repository that followed the old path has its record in `doc/plan/phase-current/`. Move it into the phase folder, record the folder, then fix the two record fields:
  ```bash
  git mv doc/plan/phase-current/* docs/plans/phase-<id>/    # intent.md, anchors.json, anchors.md, anchor-runs/
  python3 <skill>/scripts/plan_anchor_settings.py set plan_dir docs/plans/phase-<id>
  ```
  Then set `"plan"` and `"intent_ref"` at the top of `anchors.json` to `phase-<id>` and `docs/plans/phase-<id>/intent.md` (no subcommand edits them), run `validate` and `render`, and commit. Run files keep the old `anchors_path` they were written with; `coverage` and `diff` read them unchanged.
- Test changes. Fixture records and paths in `test_jev_judge.py`, `test_error_contracts.py` and `test_no_plugin_env_vars.py` move from `phase-current` to `phase-a` (`phase-z` in `test_jev_judge.py`'s record, so the missing-`intent_ref` warning is not satisfied by this repository's own `docs/plans/phase-a/intent.md`); assertions unchanged. `test_install.py::RenderingTests.test_installer_settings_match_the_installed_settings_script` also compares a `plan_dir` render and the refused values. New `test_plan_dir.py` and `test_install.py::InstallTests.test_rerun_and_switch_keep_the_plan_dir`, `test_a_placeholder_plan_dir_is_refused`.

## 0.8.5 — 2026-10-19

- The SessionStart hook claim is stated as far as it is known. 0.8.4 said the hook is registered for Claude Code only (the `install.py` docstring, REQ-072, architecture) while the README said Codex runs it once trusted. `hooks/hooks.json` sits at the plugin root, where it is found by convention, so a manifest without a `hooks` key settles nothing, and nothing in the repository registers or tests a Codex or Cursor hook. The docstring, README, REQ-072 and architecture now say: Claude Code runs it; Codex and Cursor plugin hook discovery is untested.
- The `install.py` docstring also lists the other files the installer reads: the paths the lock records (retired files), every file under each existing `.<target>/skills/plan-anchoring/` (read when the lock records none there, to spot a foreign directory, and listed to warn about stray files) and, with no lock, the paths earlier versions shipped. The installer skill says the install reads only the folder's own lock (only `--status` reports the nearest one above), lists `.beads/` from `br init` and the removal of files this version no longer ships among the writes, and says the installer can take the tracker from the settings file or detection while the skill always passes `--tracker`. No behaviour change.
- ANC-016 (repository record): `deterministic_check` says what the cited tests assert (both gate prompts take the caller's text as `item_file` and reference no plan-source descriptor or discovery step; a dry run at both gates sends that text unchanged as `state.item.text`) and that reading the text from Markdown or a tracker copy is the caller's step and untested; version 9. The anchor bead `pa-bxu` carries the v8 statement, and the plan-question bead `pa-bxu.1` names a `br` or `bd` tracker with the same tracker-name-only substitutions as the record's `question_overrides` (the two now match on `contradicted`); its judging logic is unchanged and the live rubric re-tune is pending.
- Tests are deterministic. `test_jev_failures.Interrupts` no longer times SIGINT against a FIFO with sleeps and retries: each CLI runs under a runner that sends SIGINT to itself inside the read of its input file, and the child resets SIGINT to the default first, so a parent that ignores SIGINT (a background `&` job) no longer leaves the CLI without a KeyboardInterrupt. The assertions are unchanged (CANCELED envelope with `recoverable` and the four error keys, exit 130, no traceback). The live-path failure cases patch `urlopen` to raise a refused connection instead of relying on 127.0.0.1:9 refusing. The SessionStart hook tests drop a wall-clock bound (the no-network check is static).

## 0.8.4 — 2026-10-19

- The installer docstring and skill text describe what the installer reads and writes. Both said everything the installer reads is inside the plugin directory; `install.py` also reads, at and above the destination, `.sc/plan-anchor/settings.yaml` (the destination's own, else the nearest above for `anchor_tracker`), the install lock, `.beads/` (the tracker / Dolt check), whether `.git` exists (git is never run) and the files already at the install paths, plus the home directory (to refuse global destinations and end the upward walks) and `PATH` (to find the tracker CLI). The docstring now also lists `.backup/<UTC>/` and `.backup/.gitignore` among the writes, states that sc-compose and PyYAML run in-process and `br init` (with `--init-br`) is the only external command, that a rerun keeps the locked targets, that the SessionStart hook is Claude Code only, and the exit codes (0 with negative results in `data`, 2 with a typed envelope, 130 on interrupt). The installer skill states the same briefly, reads the tracker from the nearest settings file above the folder when the folder's own sets none, keeps only the folder's own remote-judge answer, and says not to install on `newer`. REQ-067 and ADR-015 list the same reads. No behaviour change.

## 0.8.3 — 2026-10-18

- **Breaking for anyone reading Jev failures from exit 0.** A Jev call that got no answer is now a tool failure, never a negative result. `judge`, `check-fixtures`, `dedupe --jev`, `rubric` and `add --rubric` exit 2 with the typed envelope when any cell, pair or candidate still has no answer after the retries (transport and HTTP errors, `JEV.RESPONSE_INVALID`, `JEV.CONTEXT_EXCEEDED`, a per-cell `PLAN.TOO_LARGE`, a failed near-threshold confirmation, or `FIXTURE.MISSING` and malformed entries in an answers file). `error.code` is the first failure's code and `error.message` counts them ("1 of 2 judged cells got no answer from Jev: ..."). The partial work is still written and returned in `data`: `judge` returns the run as written (`data.run_path`, `results`, `summary`), `check-fixtures` its runs, `dedupe` its pairs, `rubric` its entries, and every case adds `data.failures` (`{id, code, message}` per item without an answer). Before, `judge` exited 0 with `verdict: error` cells, `dedupe` reported `likely_duplicates: []` beside unanswered pairs, `rubric` reported them as `needs_work`, and `add --rubric` turned a failed rubric into `ANCHOR.NOT_TESTABLE`, so `--allow-untestable` recorded the anchor anyway; now nothing is recorded, with or without the flag. A dry run asks Jev nothing and still exits 0. An answers file that is not an object stays exit 2.
- Refusals and no-ops exit 0. `add` of an ID already recorded (`ANCHOR.DUPLICATE`) and a statement that repeats the quote (`VALIDATION.INPUT`, on `add` and `update`) are refusals in `data.refused`, like the lint, duplicate-candidate and rubric refusals; every `data.refused` now carries `recoverable` again (`{code, message, recoverable, suggested_action}`). An `update` with nothing to change, `retire` of a retired anchor and `exclude --remove` with no exclusion to remove exit 0 with `data.changed: false` and write nothing (they were `VALIDATION.INPUT`). A real `update` keeps `data.changed` as the list of changed fields; `retire` and `exclude` report `changed: true`.
- `check-fixtures` with nothing judged (every selected check `deterministic_only`, i.e. structural anchors at the plan gate) reports `pass: false`, `judged: 0` and a `note`, instead of `pass: true`: no fixture was tested, so the command cannot say the fixtures pass. `data.judged` is new on every run.
- Run files are redacted: `save_json` applies the same redaction as stdout, so the `TYPESAFE_API_KEY` value and bearer tokens never reach a run file (or `anchors.json`), whatever input carried them (REQ-017).
- Every CLI (`jev_judge.py`, `anchor_tracker.py`, `plan_anchor_settings.py`, `anchor_runner_contract.py`, `anchor_tuning_contract.py`, `install.py`) prints a `CANCELED` envelope (`recoverable: true`, `canceled: true`, `aborted_by: "user"`) and exits 130 on interrupt (new `result.run_main`). Only `jev_judge.py` did before; the others printed a traceback.
- Settings inside a repository: the nearest `.sc/plan-anchor/settings.yaml` walking up from the working directory wins, even below the repository root (it was looked up from the git top level). `plan_anchor_settings.py show`/`set`, `anchor_tracker.py resolve`/`write` and `jev_judge.py`'s consent check all use it, so an install in `<repo>/sub` reads and writes `<repo>/sub/.sc/plan-anchor/settings.yaml` from there. `install.py --dest <repo>/sub` without `--tracker` takes the tracker from the nearest settings file above it or the enclosing repository's `.beads/` (and `--init-br` runs at the repository root) instead of failing with `TRACKER.REQUIRED`; the child settings file does not copy the parent's consent.
- Trust rule: `agent-preflight` and both gate agents now accept a `jev_judge.py` only when the install root's `.sc/plan-anchor/install-lock.json` lists it, so a hand-copied or lock-less copy is `VALIDATION.PATH`. `.agents/` is no longer a trusted harness directory (it stays a refused global location under the home directory); whether Codex installs should move to `.agents/skills` is still open.
- CI scripts exit 2 with a message, never a traceback: `check_version_sync.py --base <ref>` with a ref that does not exist, an unreadable, malformed or non-object manifest or catalog; `gen_install_data.py` when a git command fails or `legacy-owned.json` is unreadable, corrupt or not an ownership record; `install_sc_compose_ci.py` on any unexpected exception.
- Prompts: the gate agents' result envelopes drop `exit_code`. The overrides loop reports a question bead the tracker cannot show as `TRACKER.SHOW_FAILED` instead of silently judging with default questions. The planning gate no longer says a dry run passes, and lists `asserted_only` among the failing verdicts. The agents, jev-api, development-gate, planning-gate, verdict-gating and the install guide describe the rules above.
- Test changes. Existing tests that asserted the old behaviour now assert the new rule: `test_jev_judge.py` `AddTests.test_register_anchors_keep_their_id_and_refuse_duplicates`, `QuoteTests.test_statement_equal_to_quote_is_refused`, `KindTests.test_add_update_validate_kind`, `RetireUpdateTests.test_retire`, `test_update_fields_and_fixtures`, `test_update_statement_is_allowed_and_recorded`, `DedupeTests.test_jev_pass_with_answers_file_dry_run_and_opt_in`, `test_jev_live_uses_the_transport_policy`, `RubricTests.test_record_form_with_answers_file`, `test_live_candidate_uses_the_transport`, `ConfirmTests.test_fixture_answers_are_never_rejudged_and_a_failed_rejudge_keeps_the_first`, `JudgeFixtureTests.test_missing_fixture_entry_is_an_error_verdict`, `test_malformed_fixture_answer_is_response_invalid`, the `TransportPolicyTests` error cases and `PlanSizeTests.test_plan_gate_context_overflow_is_too_large_not_halved`; `test_jev_judge_exclude.py::ExcludeCommandTests.test_exclude_refuses_bad_input` (the `--remove` case); `test_error_contracts.py` (`anchor_duplicate` and `verbatim_statement` move to the refusal cases, every refusal pins `recoverable`, `fixture_missing` exits 2 and its test becomes `test_fixture_missing_is_a_tool_failure_with_the_partial_run`, and the transport cases exit 2); `test_windows_portability.py::NoHomeDirectoryTests.test_settings_lock_and_install_lookups_do_not_raise` (its lock lists the script); `test_exit_convention.py` asserts `AUTH.CREDENTIALS` for the keyless `judge` case. `layout_support.installed_scripts` writes an install lock (`lock=False` for a hand copy). New `test_jev_failures.py` (each Jev-failure path through a real process, a closed port 127.0.0.1:9 and missing or malformed fixtures; refusals and no-ops; run-file redaction with a canary key; exit 130 from each CLI on POSIX), `test_ci_scripts_exit.py` and `test_subfolder_and_trust.py`, and `test_exit_convention.py::JevJudgeErrors.test_live_judge_refusals_are_typed`.

## 0.8.2 — 2026-10-17

- Installs name only their tracker, scripts included. The seven skill scripts are now `install/templates/skills/plan-anchoring/scripts/<script>.py.j2` sc-compose templates, rendered strictly by `install.py` for `br` or `bd` like every Markdown file. At 0.8.1 they were copied verbatim, so a `br` install had 117 lines naming `bd` (and a `bd` install 90 naming `br`), all in `jev_judge.py`, `anchor_tracker.py` and `plan_anchor_settings.py`. Now a whole-word grep of an install for the other tracker finds nothing outside `references/installation-and-troubleshooting.md`, the one file that explains both. `compose-item`, `shape` and `plan-items` help and errors use the installed tracker's command names. Schemas, JSON assets, `registry.yaml` and the runtime `templates/*.md.j2` are still copied verbatim; no installed `.md` or `.py` is.
- The installed `anchor_tracker.py` and `plan_anchor_settings.py` know only their tracker. `anchor_tracker: <other>` is `SETTINGS.INVALID_TRACKER`. A `br` install over a Dolt-backed `.beads/` is `TRACKER.MISMATCH` with or without a setting (it used to detect `bd`). A `bd` install over a non-Dolt or missing `.beads/` is `TRACKER.DOLT_REQUIRED`. `write --tracker <other>` is `VALIDATION.INPUT`. Each suggested action is to rerun plan-anchor-installer with `--tracker`. A `bd` install has no `write --init`. The `br` install's `TRACKER.INIT_REFUSED` message says provisioning a Dolt-backed `.beads/` is outside this skill, without naming `bd`. Behaviour for the installed tracker is unchanged.
- `install.py` holds the dual-tracker selection and settings code itself (the installed scripts no longer carry it) and imports `result.py` and `plan_anchor_paths.py` from their template bodies, which have no template syntax. The SessionStart hook loads `install.py` instead of importing from the scripts directory.
- Switching trackers gives a tree byte-identical to a fresh install of the new tracker (lock and settings included, every target), in both directions; a test now checks it.
- The install guide's tracker-selection section describes the installed script's single-tracker rules and states switch equivalence.
- Test changes. Script tests run against a rendered install (`layout_support.SCRIPTS`); `PLAN_ANCHOR_TEST_TRACKER=br|bd` (default `br`) picks the render, and CI runs every suite job once per tracker. Without the sc-compose wheel (Python 3.9) the render uses the sc-compose CLI, and a test checks the CLI and wheel renders are identical. Tests whose fixture holds for one tracker branch on the render: the 0.8.1 assertions run unchanged against the install they hold for, and the other install asserts its own refusal. `MIXED_BY_DESIGN` loses its `scripts/*.py` entry, so `test_planted_negatives` now asserts `mixed_by_design("scripts/jev_judge.py")` is false. Template counts rise by 7 (`3 + 3 + 22 + 7`). `test_settings_lookup_picks_the_nearest_file` uses the parent's installed br copy and a br child with its own file; the bd child's own file is still the nearest and is refused as `SETTINGS.INVALID_TRACKER`. `test_br_setting_over_dolt_metadata_is_a_mismatch` checks the new message. New `RealInstallTests`: real `install.py` runs for every target with whole-word scans (and `grep -rnwI` where available), switch equivalence both ways, every installed `.md` and `.py` traced to an install template, and a planted `bd` in a script template caught.

## 0.8.1 — 2026-10-17

- Every plan-anchor CLI writes UTF-8 on every platform. `jev_judge.py`, `anchor_tracker.py`, `plan_anchor_settings.py`, `anchor_runner_contract.py`, `anchor_tuning_contract.py`, `install.py` and the SessionStart hook reconfigure stdin, stdout and stderr to UTF-8 at entry (new `result.utf8_stdio()`). On Windows a piped child Python used the locale code page (cp1252), so the report heading's `·` reached a UTF-8 reader as byte 0xb7 and the reader got no output. `anchor_tracker.py write --init` decodes `br init` output as UTF-8 (undecodable bytes replaced) instead of the locale code page.
- The nearest-install and settings walk no longer crashes when the home directory cannot be determined (Windows with no `USERPROFILE` and no `HOMEDRIVE`/`HOMEPATH`). `plan_anchor_paths.home_dir()` returns None; the walk then ends at the filesystem root, and the machine-wide global directories (`/etc/codex`, Claude Code's managed-settings directories) are still refused. Gates, `plan_anchor_settings.py show`, `install.py` and the hook used to fail with `SCRIPT.INTERNAL` ("Could not determine home directory."). `install.py --dest ~...` with no determinable home directory is `INSTALL.DEST`.
- New `tests/sc-plan-anchor/test_windows_portability.py` runs on every OS: each CLI under `PYTHONIOENCODING=cp1252` with stdout and stderr decoded strictly as UTF-8, and the lookups, the policy refusal, recorded consent, `settings show`, `install.py`'s destination check and the hook with the home directory removed (`os.path.expanduser` returns `~`, `Path.home()` raises, as on Windows).

## 0.8.0 — 2026-10-17

- **Breaking for marketplace users.** The marketplace plugin `sc-plan-anchor` now exposes one skill, `plan-anchor-installer`, and no agents. `/sc-plan-anchor:plan-anchoring` and the plugin-registered agents are gone: run the installer skill once per folder, then use the installed `plan-anchoring` skill and agents. The skill reports the installed and available versions (`install.py --dest <folder> --status`, read-only, for example "installed 0.7.3, installer 0.8.0"), asks once for a setting the folder does not record (tracker; remote-judge consent), never infers consent, never runs or recommends `bd init`, and runs `uv run "${CLAUDE_PLUGIN_ROOT}/install.py" --dest <folder> --tracker br|bd --allow-remote-judge|--no-remote-judge`. An upgrade is the same command rerun. Everything it reads is inside the plugin directory.
- Every prompt is an sc-compose template rendered for exactly one tracker; there is no neutral render, no committed rendered tree (`skills/plan-anchoring/` and `.claude|.codex|.cursor/agents/` moved to `install/templates/` and `install/harness/<target>/`), and no `install/manifest.json` (the installer reads its sources directly; `gen_install_data.py` keeps only `legacy-owned.json`, and `--render-neutral` is removed). Each target's `registry.yaml` is installed at `.<target>/skills/plan-anchoring/registry.yaml`; `anchor_runner_contract.py resolve` takes `--install-root` (`--plugin-root` stays as an alias).
- `--dest` takes any folder: a repository, or a parent folder holding repositories (a folder that is not a repository needs `--tracker` or a settings file, else `TRACKER.REQUIRED`). Only global locations are refused, with `INSTALL.DEST_GLOBAL` and exit 2: the home directory, anything inside `~/.claude`, `~/.codex`, `~/.cursor`, `~/.agents` (plugin caches included), `/etc/codex` and Claude Code's managed-settings directories, and the plugin directory itself. A non-directory is still `INSTALL.DEST`. Installing inside a repository below its root is allowed.
- Trust rule: `agent-preflight` and both gate agents accept only the canonical `jev_judge.py` of the nearest install, walking up from the working directory and stopping before the home directory (new `scripts/plan_anchor_paths.py`, installed with the scripts). A copy in a global location, a farther install's copy, or the source tree is `VALIDATION.PATH`. The plugin-root fallbacks are removed.
- Settings: the nearest `.sc/plan-anchor/settings.yaml` at or above the repository wins whole (files are not merged); `resolve` reports `settings_path` and `settings_inherited`. The disk rule is unchanged: a `br` setting over a Dolt-backed `.beads/`, inherited or not, is `TRACKER.MISMATCH`, and the message names the file in effect (the parent's absolute path when inherited). Installed prompts name one tracker, so a bd repository under a br parent install needs its own install (nearest wins).
- New SessionStart hook (`hooks/hooks.json`, `hooks/check_install.py`, standard library only): silent with no lock, a current or newer lock, or anything unreadable; one line when the nearest lock is older (`plan-anchor 0.7.3 installed, 0.8.0 available: run plan-anchor-installer (<folder>)`). It writes nothing and uses no network. Codex runs plugin hooks only after they are trusted in `/hooks`; Cursor gets no hook.
- The install guide (installation-and-troubleshooting) is rewritten for folder installs: destination, parent-folder installs and overrides (with the harness-discovery limit), upgrade and the hook, and the new known issues `INSTALL.DEST_GLOBAL` and `VALIDATION.PATH`. The skill, agent-delegation-workflow, agent-runner-contract and the plan-review agent describe the installed paths. README and CONTRIBUTING describe the new layout.
- Test changes. Source paths moved, so script tests import from `install/templates/skills/plan-anchoring/scripts` and prompt tests read fresh per-tracker renders made by `install.py`'s own renderer (`tests/sc-plan-anchor/layout_support.py`; they skip without the sc-compose wheel and fail under `PLAN_ANCHOR_REQUIRE_SC_COMPOSE=1`). The neutral-render tests are replaced by tests that each render names only its tracker (the review-workflow command is `br comments add` in br and `bd comment` in bd). Preflight tests run from an installed copy, since the trust rule refuses the source tree, with the same assertions and envelopes; the `resolve` error message changes from "plugin root" to "install root" with the flag. `test_every_template_renders_strictly_for_each_tracker` renders the 28 install templates (the skill's 5 runtime templates are copied verbatim; a new test pins that). The version check also reports a literal version in an install template's frontmatter and checks the harness sources. `test_dest_must_be_repository_root` becomes `test_dest_may_be_a_folder_inside_a_repository` plus `test_dest_must_be_an_existing_directory`. New `test_installer_skill.py`: global destinations, parent-folder trust and settings, the hook, `--status`, a self-contained copy of the plugin, and an upgrade from a real 0.7.3 install (retired files removed per the lock, then a switch to bd).

## 0.7.3 — 2026-10-17

- **Breaking for anyone setting these variables.** `TYPESAFE_API_KEY` is now the plugin's only environment variable (ANC-005, REQ-018). `jev_judge.py` no longer reads `PLAN_ANCHOR_JEV_MODEL`, `PLAN_ANCHOR_CONFIDENCE_THRESHOLD`, `PLAN_ANCHOR_MAX_ITEM_CHARS`, `PLAN_ANCHOR_MAX_CODE_LINES`, `PLAN_ANCHOR_CONFIRM_NEAR` or `PLAN_ANCHOR_JEV_URL`; setting them has no effect. The defaults (`jev-latest`, 0.6, 24,000, 8, confirmation on) are checked-in constants; use `--model`, `--threshold`, `--max-item-chars`, `--max-code-lines` and `--no-confirm` instead. The endpoint has no override: tests redirect it by patching `jev_judge.JEV_URL` in-process. A non-numeric value is now a flag usage error (`VALIDATION.INPUT`, exit 2) instead of a module-load error, and `parse_env_number` / `_env_number` are gone. `--stated-by` still defaults to the OS `USER`. The variables are removed from jev-api (environment table, endpoint, model pinning, confirmation), verdict-gating and installation-and-troubleshooting (template and render), and from `jev_judge.py`'s help and error actions. Tests plant each old variable with a wild value and assert the dry-run output, the live request, its URL and the verdict are unchanged, and scan the shipped tree for any `PLAN_ANCHOR_` string and for any environment read other than `TYPESAFE_API_KEY` and `USER`.
- Example ids are tracker-neutral: `bd-42`, `bd-41` and `bd-10`–`bd-12` become `ex-42`, `ex-41` and `ex-10`–`ex-12` in plan-anchor-questions, report-format, verdict-gating, jev-api, anchor-document, bead-layout, `anchors.example.json` and the tests. The single-tracker installer test now runs over every installed file (not only `.md`) and counts `bd-42`-style ids as a mention; its allow-list is the install guide (it explains both trackers) and `scripts/*.py` (code that supports both), each with its reason.

## 0.7.2 — 2026-10-17

- **Breaking for anyone scripting on exit 1.** Every plan-anchor CLI now follows one convention: a tool failure returns an error in the exit code; a call that ran properly and returned a negative result still ran properly. Exit 0 means the command ran (`{"success": true, "data": {...}, "error": null}`) and `data` carries the outcome, negative ones included. Exit 2 means it could not do its job (`{"success": false, "data": null, "error": {code, message, recoverable, suggested_action}}`): bad arguments, a missing or unreadable file, invalid settings, `POLICY.REMOTE_JUDGE_DISABLED`, an auth or network failure that stops the run, a missing dependency, `SCRIPT.INTERNAL`. Exit 130 stays for interrupts. No command exits 1 any more. Read the outcome field, not the exit code.
- `jev_judge.py` outcome fields: `judge` `data.summary.pass` (a failing or `error` verdict was exit 1, now exit 0 with `pass: false`); `check-fixtures` `data.pass` and `data.mismatches` (mismatch was exit 1); `validate` new `data.valid` with `data.problems` (problems were exit 1 with `success: false`, now `success: true`, `valid: false`); `lint` new `data.clean` (warnings were exit 1); `rubric` `data.pass` (`needs_work` was exit 1); `dedupe` `data.likely_duplicates` (duplicates were exit 1). The `add` quality-gate refusals (`ANCHOR.LINT` under `--strict`, `ANCHOR.DUPLICATE_CANDIDATE`, `ANCHOR.NOT_TESTABLE` under `--rubric`) and `update --strict` were exit 2 errors and are now exit 0 with new `data.added` / `data.updated` false and `data.refused {code, message, suggested_action}`; nothing is written. The verbatim-quote rule on `update` stays a `VALIDATION.INPUT` error.
- `anchor_runner_contract.py validate-fence` and `anchor_tuning_contract.py`: a request or result that was read and checked exits 0 with `data.valid` true (runner: plus `data.value`) or false with `data.violation {code, message}`; contract violations were exit 2. An unreadable file, bad arguments, a missing `--correlation-id` for a result, and `SCRIPT.INTERNAL` stay exit 2. `anchor_tracker.py`, `plan_anchor_settings.py` and `install.py` already used 0/2 and are unchanged.
- Repository scripts: `scripts/check_version_sync.py` drift and `scripts/gen_install_data.py --check` staleness exit 2 (were 1). Their job is to fail CI, so they stay nonzero, sharing exit 2 with errors; the message says which. `scripts/install_sc_compose_ci.py` failures exit 2.
- Callers read the JSON: the gate agents, the skill's Step 1, and the references (jev-api, verdict-gating, planning-gate, development-gate, triage-and-iteration, anchor-document, anchor-capture, capture-and-maintenance-workflow, agent-runner-contract, question-tuning-workflow, installation-and-troubleshooting, reference-catalog), the agent-invocation template and the README describe exit 0 with the outcome field. A test fails if a shipped prompt or reference mentions exit 1.

## 0.7.1 — 2026-10-17

- Replace the per-session remote-judge opt-in with a committed repository answer. `.sc/plan-anchor/settings.yaml` gains `allow_remote_judge: true|false` (a bool; the schema stays strict and `schema_version` stays 1). `true` lets live Jev calls through; `false` refuses them with `POLICY.REMOTE_JUDGE_DISABLED`; an absent answer refuses with the same code and an action that says to ask the user once, record the answer with `python3 scripts/plan_anchor_settings.py set allow_remote_judge true|false`, and commit the file. A non-bool value is `SETTINGS.INVALID_REMOTE_JUDGE`. `jev_judge.py` stays standard-library only and imports the settings module lazily, for live calls only; a present settings file without PyYAML is `DEPENDENCY.PYYAML` (exit 2), never a silent default. `--dry-run` and `--answers-file` need no answer. The live subcommands (`judge`, `check-fixtures`, `dedupe --jev`, `rubric`, `add --rubric`) take `--repository-root` (default `.`), found with the same lookup as `anchor_tracker.py`.
- Remove `PLAN_ANCHOR_ALLOW_REMOTE_JUDGE` and `--allow-remote` from every subcommand, the skill's Step 1, the agents, the references (jev-api, installation-and-troubleshooting, verdict-gating, planning-gate, triage-and-iteration, reference-catalog), the templates and the README. Setting the variable has no effect and `--allow-remote` is a `VALIDATION.INPUT` usage error. This removes existing names in a patch release, against CONTRIBUTING's add-only rule, by operator decision: an autonomous run must not be asked for consent every session. Agents never write `allow_remote_judge` and return `POLICY.REMOTE_JUDGE_DISABLED` unchanged; the skill asks once when the answer is absent and never infers consent from existing run files or past runs.
- New `scripts/plan_anchor_settings.py show` and `set allow_remote_judge true|false`, which keep the other keys, refuse to overwrite a malformed file, and report the paths to commit. `anchor_tracker.py write` keeps the answer. The installer takes `--allow-remote-judge` / `--no-remote-judge`; a rerun without either keeps the recorded value. This repository records `allow_remote_judge: true`.
- Argparse usage errors in `jev_judge.py`, `anchor_runner_contract.py` and `anchor_tuning_contract.py` are `VALIDATION.INPUT` envelopes on stdout with exit 2 instead of argparse text, and `anchor_runner_contract.py` maps an unexpected exception to `SCRIPT.INTERNAL` like the other scripts. `jev_judge.py validate` still exits 1 on problems.
- The committed (neutral) render no longer falls back to bd: SKILL.md, development-review-workflow, report-format, plan-size-and-shape, reference-catalog and bead-layout show `"$ANCHOR_TRACKER"` or both trackers' commands. The br and bd renders are unchanged.

## 0.7.0 — 2026-10-17

- Add `plugins/sc-plan-anchor/install.py`, which vendors the skill and agents into a repository: `uv run plugins/sc-plan-anchor/install.py --dest <repo> [--tracker br|bd] [--target claude,codex,cursor] [--init-br] [--overwrite] [--dry-run]`. Inline script metadata (PEP 723) supplies PyYAML and the `sc-compose` wheel, so no pip step is needed; the header pins CPython 3.11 because sc-compose 1.7.0 publishes 3.11 wheels only, and the code itself runs on 3.9+. Installed text names one tracker: tracker-specific skill references and agent bodies are strict sc-compose templates in `install/templates/` rendered for `br` or `bd`, and the committed plugin tree is their `neutral` render (tests pin committed == neutral and that a br install has no bd command or wording and vice versa). Both gate agents render the selected tracker.
- The installer records version, tracker, targets and every file's sha256 in `<repo>/.sc/plan-anchor/install-lock.json`, the only state it keeps. Reruns replace only unchanged owned files, remove files this version no longer ships (for example `anchor-question-tune.md` and the skill's old `tests/`), refuse with `INSTALL.CONFLICT` naming a modified or foreign file unless `--overwrite` moves it to `<repo>/.backup/<UTC>/`, and never write over unowned files; every check runs before any write. A pre-lock install migrates once by matching bytes against every earlier release (`install/legacy-owned.json`, generated from git history by `scripts/gen_install_data.py`, as is `install/manifest.json`).
- Tracker choice reuses `anchor_tracker.py`'s rules (`--tracker`, else `anchor_tracker` in `.sc/plan-anchor/settings.yaml`, else detection) and writes the setting. bd requires a Dolt-backed `.beads/`; with no `.beads/` the install fails with `TRACKER.NOT_INITIALIZED` unless `--init-br` runs `br init`. `bd init` is never run or recommended. Rerunning with the other `--tracker` re-renders every installed target and updates the setting; it does not migrate issue data. Rewrite `references/installation-and-troubleshooting.md` around the installer and update the README install section (reference-catalog, installation-and-troubleshooting).
- Both gates judge the sprint text the caller already wrote (ADR-PA-0014, REQ-PA-0057; supersedes ADR-005's plan-source normalization). `anchor-plan-review` and `anchor-sprint-review` take `item_id`, `item_title` and `item_file`, the Markdown sprint file, the bead as the selected tracker shows it (`"$ANCHOR_TRACKER" show <id> --json` with `compose-item`), or text from the caller's context, in any layout, and pass it to `jev_judge.py judge --item-file` unchanged; descriptor mode, `item_path` and the legacy `bead_id`/`sprint_id` inputs are removed. The development gate now resolves its tracker with `anchor_tracker.py resolve` like the planning gate and reads question beads with it, replacing the 0.6.1 scope (planning gate only). `jev_judge.py` keeps its size cap and `PLAN.TOO_LARGE`; `lint --plan-items` accepts bd/br `show --json` output or a JSON list of ids, no longer `discover` output. `scripts/plan_source.py` and `references/plan-source-contract.md` are no longer shipped; an upgrade removes them.
- Indented template branches keep their indentation and nested frontmatter renders cleanly; CI adds an `installer` job (CPython 3.11, Linux and macOS) that installs the wheel and fails instead of skipping the rendering tests.

## 0.6.1 — 2026-10-17

- Make `VERSION` the single source of truth. Every shipped version declaration now equals it exactly; per-artifact patch drift is retired, and everything moves to 0.6.1 (SKILL.md was 0.5.5, references and agents ranged 0.5.0-0.5.3). The Claude marketplace entry now carries `version` too; the Codex (`.agents/plugins/marketplace.json`) and Cursor marketplace entries define no version field, so the plugin manifests they point at carry it. `check_version_sync.py` discovers metadata by glob instead of a fixed list, and its `--base` rule is now: a PR that changes shipped content (`plugins/` or a marketplace manifest) raises `VERSION` and changes this file. New `tests/sc-plan-anchor/test_version_ssot.py` runs the same discovery, requires the `## VERSION` entry here, and proves a planted drift and an unversioned new agent are reported by path. Template `metadata.version` and `schema_version` values are wire-contract versions pinned by the schemas and stay independent.
- Route planning reviewers through complete Markdown or bd/br sprint descriptors, independently selecting bd/br anchor storage. Preserve legacy bead callers, validate normalized item digests, and align all harness prompts and invocation instructions (edited artifacts 0.5.0 → 0.5.1).
- Select the planning gate's anchor tracker with `scripts/anchor_tracker.py` instead of a hardcoded `ANCHOR_TRACKER=br`. An explicit `anchor_tracker` in the committed `.sc/plan-anchor/settings.yaml` (`schema_version: 1`, strict keys) wins and is checked against disk: `bd` only with a Dolt-backed `.beads/`, `br` only without one; otherwise a Dolt-backed `.beads/` detects `bd` and anything else `br`. `resolve` is read-only; `write` persists the choice for commit and `write --init` runs `br init` (fixed argv) when there is no `.beads/`. The skill never runs or recommends `bd init`; Dolt provisioning is outside its scope. New code uses a frozen-dataclass `Result[T, E]` (`scripts/result.py`) with typed errors and the `{success, data, error}` envelope. PyYAML (5.1+) is now required by `anchor_tracker.py` only; other scripts stay standard-library only. Document br install/bootstrap/sync, the selection rules, and the settings file; this repository pins `anchor_tracker: br`. Scope: planning gate (`anchor-plan-review`) only (0.7.0 extends tracker selection to the development gate, ADR-PA-0014); the development gate (`anchor-sprint-review`) is unchanged and still uses `bd` (SKILL.md, planning-review-workflow, agent-delegation-workflow, anchor-plan-review 0.5.1 → 0.5.2; installation-and-troubleshooting, bead-layout 0.5.0 → 0.5.1).
- Harden anchor tracker selection from review: `anchor_tracker.py` reports an absolute `cli_path`, so `write --init` no longer breaks when `which` answers relative to the caller's directory (Windows current-directory search, relative PATH entries; the Windows CI failure). Every error now exits 2 with the typed error on stdout, matching `jev_judge.py`/`plan_source.py` (exit 1 stays reserved for a completed run with a negative result); argument errors are `VALIDATION.INPUT` envelopes, not argparse text; an unanswerable `git check-ignore` is reported instead of silently returning null. Tracker tests skip with a stated reason when PyYAML is absent, and CI adds a `dependency-floor` job that runs the suite without PyYAML and on PyYAML 5.1. Document that `item_path` holds one `data.sprints` element, not the discovery envelope, and correct the sc-compose minimum to 1.7.0 (SKILL.md, planning-review-workflow, agent-delegation-workflow 0.5.2 → 0.5.3; installation-and-troubleshooting 0.5.1 → 0.5.2).
- Refactor `plan_source.py`, `anchor_runner_contract.py`, `anchor_tuning_contract.py` and `jev_judge.py` onto the shared `Result[T, E]` (`scripts/result.py`): expected failures are returned as `Err` values and propagated explicitly instead of raised, and only each CLI boundary turns one into the JSON envelope and exit code. No behavior change: envelopes, error codes, messages, `recoverable`/`suggested_action`, exit codes, run files and flags are byte-for-byte identical, pinned by new characterization tests (`test_error_contracts.py`) and Result tests (`test_result.py`) (SKILL.md 0.5.3 → 0.5.4).
- Review fixes for the Result refactor: `plan_source.py parity` returns a typed `SOURCE.PARITY_INPUT` envelope (exit 2) for JSON that is not a discovered plan instead of a KeyError/TypeError traceback, and its CLI maps any unexpected exception to `SCRIPT.INTERNAL`. `anchor_tuning_contract.py` now follows the repo convention: one `{success, data, error}` envelope, exit 0 with `data: {valid, sha256}` on a pass and exit 2 with a typed error otherwise (contract codes, `VALIDATION.MISSING_FIELD`, `VALIDATION.JSON`, `VALIDATION.SHAPE`, `SCRIPT.IO`, `SCRIPT.INTERNAL`), replacing `{valid: false, error: "CODE: detail"}` with exit 1 and a traceback for non-object input. The plan_source error-envelope test builds a platform-absolute path, fixing the Windows CI failure (SKILL.md 0.5.4 → 0.5.5; anchor-tuning 0.5.0 → 0.5.1; question-tuning-workflow 0.5.0 → 0.5.1).

## 0.5.0 — 2026-10-14

- Require predecessor objects for every protocol migration, including the
  first history event, in request/result schemas and the relational contract.
  Exercise real before/after histories in calibration regression tests.

- Accept initial tuning-history events without a predecessor and preserve existing evaluator authority IDs in calibration request and result contracts.
- Align the tuning result template and JSON schema with the shared runner's
  versioned response envelope, including failures. Add regression coverage
  across rendered testability, tuning, triage, and error responses.
- Clarify that the calibration descriptor and frozen corpus have independent
  schema versions, use the corpus's canonical JSON digest, and preserve its
  legacy `atomicity` labels as the `single_constraint` role.
- Publish the minor release with synchronized artifact and manifest versions.

- Package `sc-plan-anchor` for the Cursor marketplace. Gate subagents pin unversioned Composer; the independent tuner pins unversioned Grok at high effort (`grok[effort=high]`). Cursor launches them with the Task tool and does not fall back to the parent chat.
- Keep Claude, Codex, and Cursor agent bodies and registry comments identical. Harness differences stay in frontmatter and registry paths.
- Keep maintainer tests outside the marketplace plugin at
  `tests/sc-plan-anchor/`, so installing the skill does not redistribute the
  upstream unit suite or invite consumers to wire it into their own CI.
- Rebuild progressive disclosure from the current tested skill language: keep
  dependency verification, agent delegation, design positions, and hard stops
  in `SKILL.md`; move each operation's existing workflow text verbatim behind a
  role router without changing Jev, gate, tuning, tracker, or agent behavior.
- Pin CI and the skill baseline to the released `sc-compose` 1.7.0 CLI on
  Linux, macOS, and Windows, and declare the JSON Schema test dependency.
- Add one shared agent-runner contract that resolves a registered Claude or
  Codex agent once, validates a single typed fenced request/result, detects
  post-resolution definition changes, and writes only redacted attestations.
- Calibrate the five-question anchor-testability rubric against a frozen,
  plan-independent 17-case oracle: 85/85 semantic cells and 4/4 statement-only
  duplicate cases matched across byte-identical live Jev repeats. Requirement
  form is deterministic lint; low-confidence cells are inconclusive and
  competing confident answers are unstable.
- Separate question-tournament semantic calibration from the unchanged
  fail-closed production confidence gate, and carry source-neutral canonical
  tuning history across Markdown and `bd`/`br` plan sources.
- Install the Phase A `anchor-tuning` dogfood agent in both harness registries
  (Opus for Claude, Sol for Codex) and add schema-validated `sc-compose`
  templates for tune requests, review feedback, and Standard-envelope results.
- Package the fully qualified `sc-plan-anchor` plugin in Claude and Codex repository marketplaces. Claude declares its Sonnet/Opus agents in the plugin manifest; Codex discovers the shared skill and the skill launches its bundled Luna/Sol definitions explicitly through the Agent tool.

## 0.4.0 — 2026-10-10

- Split harness adapters: Claude Code gate agents use Sonnet and its independent question tuner uses Opus; Codex gate agents use Luna and its tuner uses Sol. Claude invocation now names the Agent tool, and both registries are version-checked.
- Made question tuning independent of the planner. The tuner derives and freezes an oracle from approved intent and anchors before its first Jev call, iterates wording against role-level expectations without a plan-pass objective, and returns the oracle digest, rationales, run IDs, and acceptance table.
- Added `agent-preflight` to canonicalize and confine agent inputs to the Git workspace, reject unsafe identifiers and PR numbers, and require the running judge to match the selected script. Agents validate harness-controlled script paths before execution.
- Redact the live TypeSafe key and bearer credentials recursively from all script output. Installation reads the key silently instead of placing it in a command line.
- `diff` now reports composed-item growth. Remediation defaults to cuts and replacements; a failing-to-passing edit may grow only when added text traces to a locked ANC/REQ/ADR that predates the failed run.
- Documentation consistently treats Jev as required for the normal capture, tuning, fixture, and gate workflow while preserving offline dry-run and fixture-answer support for development and CI. Examples now use measured, non-placeholder metadata.
- Planning gate sends a bead whole when it fits one Jev request (`--max-item-chars`, and `--max-request-bytes` for every anchor). Otherwise blocks longer than `--max-code-lines` are reduced to signatures one at a time, longest first, until it fits. `PLAN.TOO_LARGE` is unchanged. Measured on a 13-bead plan with 6 anchors: underspecified cells went from 15 to 8, and passing beads from 1 to 6 (`docs/experiments/2026-10-10-redact-only-when-oversize.md`).
- Planning gate is a quality loop: Jev's failing verdicts and low confidence are the planner's signal to fix the bead, then re-run. `underspecified` results carry `low_questions`, printed as `Low:` report lines. `anchor-plan-review` returns Jev's ruling unchanged plus `to_fix` per failing cell, resolves overrides deterministically, and can reuse a run after one timed-out or malformed agent response without another Jev call.
- Fixed directive gating so a low-confidence, `unclear`, or otherwise non-confident `no` conflict answer is `underspecified`; only a confident conflict `no` can reach `asserted_only` or `satisfied`.

## 0.3.0 — 2026-10-10

Shaped by first use on a real multi-sprint plan and 245 live Jev requests against it (`docs/experiments/2026-10-10-phase-h-jev-experiments.md`).

- Anchors: `statement` is a testable requirement; the user's exact words are a separate immutable `quote`. `add` refuses a statement equal to its quote and near-duplicates (`ANCHOR.DUPLICATE_CANDIDATE`); `update --statement` rewords with history; `retire` replaces hand edits.
- Anchor `kind`: `directive`, `prohibition` (judged on contradiction only), `structural` (deterministic check only, verdict `deterministic_only`).
- New subcommands: `lint` (testability rules), `rubric` (Jev-judged testability, six criteria), `dedupe` (lexical, optionally Jev), `shape` (per-bead size, code/prose, references, repeated paragraphs), `compose-item --for plan|dev`, `diff --expected`.
- Planning gate judges title, description and acceptance criteria; never shortens prose; long code goes to Jev as signatures; an oversized bead is `PLAN.TOO_LARGE` and triaged as a symptom (unapproved work, prose and ceremony, split last).
- Gate caps: plan 24,000 bytes (what Jev reads reliably), dev 64,000. Near-threshold cells are re-asked once; every result carries `leaning`.
- New agent `anchor-question-tune` (background): proves and refines per-anchor question wording against fixtures and known beads.
- New references: `planning-gate`, `development-gate`, `question-tuning`, `triage-and-iteration`, `plan-size-and-shape`, `measured-behaviour`.
- 134 offline tests; CI on Linux, macOS, Windows.

## 0.2.0 — 2026-10-10

- Script hardened from QA review: three attempts per anchor with backoff, context-window shortening at the development gate, response validation, exit codes 0/1/2, dry runs written to the run directory, `compose-item`, `update`, `check-fixtures`.
- Agents gain `script` input, Invocation sections and the Codex/Cursor inline fallback; `bd comment --file` fixed; per-gate references added.
- First live verification against `jev-1.13.0` on both gates. Installed in sc-lint (PR #207).

## 0.1.0 — 2026-10-09

- Initial skill: SKILL.md, nine references, `jev_judge.py`, question sets, templates, `anchor-plan-review` and `anchor-sprint-review` agents, registry.
