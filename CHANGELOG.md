# Changelog

This changelog describes development previews and the beta candidate; no stable or package-index release is claimed.

## 0.1.0b1 (candidate; planned GitHub tag `v0.1.0-beta.1`)

- Preserve the development preview's implementation, example, tests and MIT license without byte changes.
- Update Python package version to PEP 440 beta notation, and describe source/wheel installation for the planned GitHub prerelease.
- The fixed beta source and CI evidence passed review: [CI 52553848679](https://github.com/sbtook/stepseal-sqlite/actions/runs/52553848679) reached 12/12 at `e797704`. A later documentation revision `89b0497` also passed [CI 53252966536](https://github.com/sbtook/stepseal-sqlite/actions/runs/53252966536), 12/12. Release approval is separate; no production-readiness claim.

## 0.1.0.dev2 — ordinary data consistency revision

- Preserve valid observed clock floor across handled failed operations and reopen; report clock provider failure explicitly and suspend writes on clock-floor persistence failure until host reconciliation.
- Check prior completed step receipt history before allowing subsequent claims or callback invocation. A damaged prefix remains unresolved; no fabricated receipt or automatic repair.
- Add ordinary data-integrity regressions for expired observed time followed by provider failure, failed reopen, repeated request failure, storage reconciliation and missing/inconsistent predecessor receipts. The prior second independent review was incomplete; no independent passing verdict.
- Initial [CI run 52465708051](https://github.com/sbtook/stepseal-sqlite/actions/runs/52465708051) passed all 12 OS/Python matrix jobs at commit `75812e3`; this does not constitute production readiness or independent acceptance.

## 0.1.0.dev1 — revised after independent review

- Replace raw SQLite callback connection with a structured preauthorized table capability; prohibit callback SQL/DDL, unsupported triggers and foreign-key grants; poison failed operations and disable statement caching.
- Pre-generate claim tokens in host before dispatch; retain them across lost-worker response; consume each callback right durably once, and enforce persisted attempt limit.
- Persist observed time on failure, snapshot input operations, validate stored step identity, and reject stale claims/clock rollback.
- Normalize callback result to JSON and check both durable receipt records before serving cached results. Read receipt lock failure returns unknown.
- Add regressions for the earlier escaped-write issue, actual child exit after claim, failure/recovery, clock, budget, receipt consistency, capability and contention. New schema; no legacy DB migration. Independent re-review remains pending.

## 0.1.0.dev0 — earlier review candidate

- Extract original local SQLite workflow checkpoint, attempt, receipt and recovery logic and create a trusted local callback prototype.
- Initial 14 regression tests passed; separate independent review found critical transaction and claim boundary defects. Not suitable for publication. Preserve it only as historical internal evidence.
- Prepare bilingual docs, repository templates and unexecuted CI matrix.
