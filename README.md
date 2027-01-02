# StepSeal SQLite

**Resume a local agent workflow without repeating a committed database mutation.**

[简体中文](README.zh-CN.md) · [API reference](docs/API.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md)

A lightweight, SQLite-backed workflow checkpoint library for trusted Python applications. Persist ordered steps, claim attempts atomically and recover after a verified worker exit. A single transaction commits your local SQL effect and its receipt. No resident model, external service or runtime package dependencies are required.

> **Status:** MIT-licensed beta candidate, `0.1.0b1` (planned GitHub prerelease tag `v0.1.0-beta.1`). Earlier independent review identified material defects, and a second independent review did not complete. This beta candidate preserves the preceding development preview's implementation and tests; it changes version metadata and release documentation only. Source and installed-wheel tests have passed locally. GitHub Actions [CI run 52553848679](https://github.com/sbtook/stepseal-sqlite/actions/runs/52553848679) passed all 12 jobs for the tested beta commit [e797704](https://github.com/sbtook/stepseal-sqlite/commit/e797704b19c76b9030de7bb9fee9366535820563) after the previously cancelled macOS/Python 3.11 job was rerun successfully. Independent review accepted the source and CI evidence for that fixed commit only. Release approval remains separate and pending. This candidate is not yet released, production-ready or a published package-index distribution.

## Why this component?

An autonomous agent may be interrupted between two operations. If it simply restarts the entire plan, it can repeat work that was already committed. Checkpoints make the local progress explicit, durable and observable.

| Capability | Mechanism |
| --- | --- |
| Resume a workflow | Ordered steps stored in SQLite; `next_step` selects the first unfinished step |
| Avoid repeat local effects | Application SQL and receipt share one transaction |
| Handle interruption | A committed receipt wins; running remains unknown until trusted reconciliation |
| Fence stale workers | A new claim token prevents an old running claim from committing |
| Bound attempts | Durable UTC-day budget, per-step attempt cap and workflow deadline |

## Three-minute quick start

From this local source tree, with Python 3.10+ available. A virtual environment is recommended. Activate it using your platform's normal method, then run:

```sh
python -m pip install .
python examples/local_workflow.py
python -m unittest discover -s tests -v
```

For the example, three fictional records are processed. The checkpoint object is reopened after the first two steps; the last step then completes. Its actual final output includes:

```text
Final application rows: [('record-a',), ('record-b',), ('record-c',)]
```

For a published prerelease wheel, download the verified `stepseal_sqlite-0.1.0b1-py3-none-any.whl` from the project's [Releases page](https://github.com/sbtook/stepseal-sqlite/releases) and install locally with `python -m pip install ./stepseal_sqlite-0.1.0b1-py3-none-any.whl`. Until the prerelease is published, install from the checked-out source.

The example uses a temporary database and removes it on exit. It never contacts an agent provider or uses credentials. Runtime dependencies: Python standard library. Build dependencies: setuptools and wheel, resolved by pip. See [installation and CI](docs/VALIDATION.md) for local and cross-platform verification details.

## A minimal API example

The host precreates ordinary application tables, grants specific table names at initialization, and supplies a trusted callback. The callback receives a narrow `LocalSQL` capability instead of a raw connection. This example uses a temporary database so repeated runs are independent:

```python
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
from stepseal_sqlite import Checkpoints


def effect(sql, operation):
    sql.insert("results", {"item": operation})
    return {"item": operation}


with TemporaryDirectory() as tmp:
    path = Path(tmp) / "work.sqlite"
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("CREATE TABLE results(item TEXT PRIMARY KEY)")
        conn.commit()
    cp = Checkpoints(path, application_tables=("results",))
    cp.create("workflow-a", ["first", "second"])
    step = cp.next_step("workflow-a")
    token = cp.new_token()  # persist before dispatching an independent worker
    claim = cp.claim(step["op_id"], token)
    if claim["status"] == "claimed":
        cp.commit_local(step["op_id"], token, effect)
        print(cp.receipt(step["op_id"]))
```

For recovery, a **trusted host** must establish worker exit and retain its pre-generated token (saved before dispatch, even if claim response is lost). It may then call `recover_local(op_id, old_token, verified_worker_exit=True)`. A timeout or missing response alone is not proof the worker stopped. Each claim permits one callback invocation only, even if it fails; verified recovery followed by a fresh claim consumes a fresh attempt and uses a different token. Failed callbacks cannot continue writing after a caught SQL error. `next_step() == None` can mean done, failed, or running; use `workflow_status` and `receipt` to distinguish them. The host remains responsible for authentication, authorization and worker lifecycle.

## Architecture

```mermaid
flowchart LR
    H[Trusted host / agent runtime] --> C[Checkpoints API]
    C --> W[Workflow & ordered steps]
    C --> A[Durable attempt budget]
    C --> X[Same-connection local transaction]
    X --> E[Application SQL effect]
    X --> R[Committed receipt & cursor]
    W --> D[(Local SQLite)]
    A --> D
    E --> D
    R --> D
    H -->|Verified worker exit + old claim| C
```

The callback operates through structured `LocalSQL.select`, `insert`, `update`, and `delete`, against only explicitly granted ordinary application tables on the same SQLite connection. Arbitrary SQL/DDL, triggers/FK grants and transaction control are unsupported. Schema changes happen in host-controlled setup, outside callbacks. A failed local transaction does not create a receipt. If a worker stops after the commit but before returning the result, the host can read the committed receipt without executing the mutation again. If the outcome is unknown, the host cannot automatically retry an external operation.

## What was tested?

| Environment / property | Evidence |
| --- | --- |
| Preceding development preview: Windows, CPython 3.12.7, SQLite 3.45.3 | 37/37 regression tests passed from source; 37/37 from an installed wheel in a clean venv |
| Beta candidate: Windows, CPython 3.13.9, SQLite 3.51.0 | 37/37 regression tests passed from source; 37/37 from an installed wheel in a clean venv |
| Beta candidate: Linux, CPython 3.12.16, SQLite 3.55.0 (independent reproduction) | 37/37 from source; 37/37 from an offline-built wheel installed in a clean venv; demo produced three distinct rows |
| Local process interruption | Child exit before commit rolled back; child exit after commit preserved the receipt; exit after claim recovered using host pre-saved token |
| Concurrency | Eight competing threads produced a single claimed attempt |
| Demo | Three distinct committed records after reopening the checkpoint |
| Preceding preview: Ubuntu / Windows / macOS, Python 3.10–3.13 | [CI run 52465708051](https://github.com/sbtook/stepseal-sqlite/actions/runs/52465708051): 12/12 jobs passed installation, regression tests and the example at commit `75812e3` |
| Beta candidate: Ubuntu / Windows / macOS, Python 3.10–3.13 | [CI run 52553848679](https://github.com/sbtook/stepseal-sqlite/actions/runs/52553848679), attempt 4: 12/12 final successful jobs at commit `e797704` (one previously cancelled job rerun) |

The earlier audit reproduced an escaped write after a constraint rollback; corresponding revised structured capability regression demonstrates zero escaped writes and one effect after verified recovery. Independent Linux reproduction and review of the fixed beta source and CI evidence are complete; a separate release decision is required before publication. These results are from synthetic fixtures on a local database, not production validation or a guarantee beyond the tested commit and environments. See [validation](docs/VALIDATION.md).

## Scope and limitations

- The callback must be **trusted** synchronous Python using only the structured `LocalSQL` capability and explicit table grant. Do not let model output generate arbitrary Python, use raw SQL or private connection internals, open another connection, change authorizers, access files or contact external services. The host precreates tables and owns schema changes.
- The capability, statement-cache disablement, transaction guard and poisoning are defense in depth against accidental misuse, not a Python security sandbox. Trusted Python can still bypass the contract using introspection or external operations. Never execute untrusted user/model code. Authentication, authorization, encryption, retention, process exit validation and storage permissions belong to the host.
- No distributed guarantees, external API idempotency, model inference or semantic truth checking. Running is unknown; lack of a receipt does not establish an external effect was absent.
- One database is one trust boundary. Local disk is recommended; do not expose database access or receipts to untrusted users. Results are JSON, limited to 64 KiB. Observed clock values are retained across handled transaction failures and reopen; observed rollback is rejected. A failed clock provider raises `ClockUnavailable`; storage failure while persisting an observed floor pauses writes for that instance until host reconciliation with its retained floor. No elapsed time unobserved due to a crash can be reconstructed. A damaged preceding receipt blocks later claims and callback execution; restore from trusted backup or reconcile application records separately, not by synthesizing receipts. Receipt lock failures are returned as unknown, not rollback. The new schema is incompatible with the previous unpublished candidate; use a fresh database. No migration or long-term compatibility promise yet.

## Project layout

```text
src/stepseal_sqlite/     Library
examples/                  Runnable local example
tests/                     Standard-library regression suite
docs/                      API and validation notes
.github/                   Test workflow and issue/PR templates
```

## License and contributions

Licensed under the [MIT License](LICENSE), copyright 2026 sbtook. [Contributing](CONTRIBUTING.md) describes review practices. See [provenance](PROVENANCE.md) for source and dependency boundaries. No package-index availability or trademark rights are implied.
