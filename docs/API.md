# API reference (`0.1.0.dev2`, development preview)

`from stepseal_sqlite import Checkpoints, LocalSQL, UnknownReceipt, ClockUnavailable`

The trusted host precreates its own ordinary tables and stores a claim token before dispatching a worker. Use a new database: this candidate is intentionally incompatible with the earlier unpublished schema and raw-connection callback API. No migration is implemented.

| Method | Parameters | Result |
|---|---|---|
| `Checkpoints(path, *, clock=time.time, daily_limit=100, application_tables=())` | Persistent local file; trusted epoch-seconds clock; 1–100000 attempts/day; explicit precreated table grant | Store; config checked against persisted database on reopen |
| `reconcile_clock(minimum_observed)` | Trusted host retains a valid observed lower bound after persistence failure | Checks restored clock and persisted floor, clears current instance hold when consistent; does not recover claims |
| `new_token()` | None | Fresh random host token; persist before dispatch |
| `create(run_id, operations, *, ttl=3600, max_attempts=3)` | ID 1–100 chars; list of 1–100 immutable strings, 1–300 chars each; TTL greater than 0 up to 604800s; 1–10 attempts | None; exact specification and stored steps verified on replay |
| `next_step(run_id)` | Workflow ID | First pending step or None; None may mean running, failed, or done |
| `workflow_status(run_id)` | Workflow ID | Persisted status/deadline/unfinished step; completed receipt consistency checked |
| `claim(op_id, token)` | Step ID and pre-saved unused random token | Dict: `claimed` + token, `cached` + result, `not pending`, `prior step not finished`, `inactive workflow`, `attempts exhausted`, or `daily budget exhausted` |
| `commit_local(op_id, token, effect)` | Exact token and trusted `effect(sql, operation)` callback | Canonical JSON result; committed results replay without effect; stale/consumed/inconsistent claims fail |
| `receipt(op_id)` | Step ID | `committed`, `unknown`, `not_committed`, or `missing`; committed returns normalized result; unknown includes lock/inconsistency |
| `recover_local(op_id, token, *, verified_worker_exit=False)` | Original pre-saved token and trusted exit confirmation | `committed`, `pending`, `expired`, `failed` or `unknown`; rejects unverified/stale requests |

`LocalSQL` exposes only `select(table, columns, where=None, limit=100)`, `insert(table, values)`, `update(table, values, where=...)`, and `delete(table, where=...)`. Mapping conditions are equality (None means IS NULL); update/delete require a nonempty condition. Identifiers are bounded simple names; method values are SQLite-bound scalars. Table names must be in the persisted grant. No raw SQL, DDL, views, virtual tables, trigger or foreign-key grants. Precreate tables outside callbacks using the trusted host; avoid untrusted schema, UDFs and external callbacks. A failed operation poisons the entire callback, including if its exception is caught. Results must be JSON serializable and at most 64 KiB; tuple compatibility is normalized to JSON array on first and replayed return. None is legal JSON null; use receipt status to distinguish committed null from absence.

## Lifecycle and recovery

`pending` → `running` → `done`. Each claim charges a durable UTC-day attempt. One callback invocation right is durably consumed **before** executing it; repeated calls with the same claim cannot repeat a failed callback. App changes, receipt and step completion commit in one transaction. A callback exception rolls back the transaction, and the consumed claim remains unresolved until trusted verified worker exit. A new claim is required to retry. Host confirms a worker stopped by its real process/task lifecycle; it must not use timeout as proof of exit. Host must retain the original token independently of the worker before dispatch; otherwise recovery is not authorized. This covers worker exit after claim commit but before return. An existing consistent committed receipt wins.

Deadlines and valid observed clock advances are persisted across successful operations, reopen, and handled transaction failures. Invalid input rejected before reading the clock does not create an observation. Read-only `receipt` and `workflow_status` do not sample the clock. A backward clock fails closed. A clock provider exception or invalid sample raises `ClockUnavailable`; no fallback clock is guessed. Restore the trusted provider to an established non-decreasing time before mutation, and use normal verified worker-exit recovery for any consumed claim. If persisting an observed floor fails, the instance holds mutations and the exception includes `observed_floor` where known. The host must retain this floor independently, reconcile storage, and call `reconcile_clock(retained_floor)` only when trusted time is at least that floor and the database floor. This does not authorize a retry. If the process restarts before persistence and the floor evidence was lost, the library cannot prove time; stop and reconcile manually. Unobserved clock changes due to process or machine failure cannot be reconstructed.

Before a subsequent step is returned, claimed, or invoked, the prior completed prefix must have matching local receipt and result records; missing, malformed, or inconsistent receipts produce `UnknownReceipt` or an unknown receipt response rather than enabling a later effect. Restore/reconcile the database externally using independently trusted application records, not by inserting fabricated receipt data. A read-lock timeout returns `unknown`, never proof of rollback. SQLite write timeout is 5s and raised normally; reconcile before attempting further work. All claims/receipts are only local DB semantics, never proof of external side effects.

## Trust boundary

Structured SQL is defense in depth for trusted host code, not isolation against malicious Python. Do not expose a capability, token, database, or callback execution to arbitrary model-authored/untrusted code. User authentication, authorization, process management, encryption, backup and deletion belong to the host. No external-effect idempotency, distributed consensus, migrations or production-readiness guarantee.
