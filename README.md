# StepSeal SQLite

**Resume interrupted Python workflows without repeating committed SQLite changes.**

[简体中文](README.zh-CN.md) · [API reference](docs/API.md) · [Validation](docs/VALIDATION.md) · [MIT License](LICENSE)

StepSeal is a small checkpoint library for local workflows, background jobs and agent applications. It records ordered steps, their claims and their results in SQLite. Your application changes and the corresponding receipt commit in the same transaction, so a restarted worker can tell what finished and what still needs attention.

Python 3.10+. No runtime dependencies beyond the standard library. No model calls, message queue or extra server required.

## When is it useful?

Imagine a job that processes records A, B and C. It finishes B, commits the change, and then the process stops before reporting success. On restart, should it run B again?

StepSeal keeps a durable receipt with each committed local change. A restarted host can read that receipt and continue at C instead of applying B twice. If the result is unknown, it waits for reconciliation rather than guessing.

- **Resume in order:** keep the first unfinished step across database reopen.
- **Commit once locally:** write application SQL and its receipt in one SQLite transaction.
- **Recover a stopped worker:** reconcile the original claim after the trusted host confirms worker exit.
- **Limit attempts:** persist per-step attempt limits, UTC-day claim budgets and workflow deadlines.

## Try it

Clone or download this repository. In a fresh virtual environment, run from the source directory:

```sh
python -m pip install .
python examples/local_workflow.py
```

Use `python3` if that is how your system provides Python. The package builds with setuptools and wheel but has no third-party runtime dependencies.

The [example](examples/local_workflow.py) runs a three-step workflow in a temporary database. After two records, it releases and reopens the checkpoint object. The last step finishes, producing:

```text
Final application rows: [('record-a',), ('record-b',), ('record-c',)]
```

The example needs no account or API key and cleans up its temporary database. It demonstrates reopening, not a crash. Actual process interruptions are covered by the tests below.

## A minimal API example

Create your own table once, grant it to the library, and commit a step:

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

Use `create`, `next_step`, `claim`, `commit_local` and `receipt` from the same workflow. To reconcile an interrupted running step, a trusted host must keep the original pre-dispatch token and independently establish worker exit before calling `recover_local(op_id, old_token, verified_worker_exit=True)`. A timeout is not evidence that a worker stopped. Reclaimed work needs a fresh token and consumes a fresh attempt. `next_step() is None` may mean done, failed or waiting on a claim; read `workflow_status` and `receipt`.

For each method, return state and recovery rule, see the [API reference](docs/API.md).

## How it works

```mermaid
flowchart LR
    H[Host / worker manager] --> C[Checkpoints API]
    C --> W[Ordered steps and claims]
    C --> T[One SQLite transaction]
    T --> E[Application change]
    T --> R[Receipt and step progress]
    W --> D[(SQLite)]
    E --> D
    R --> D
    H -->|Verified exit and original claim token| C
```

The trusted callback uses `LocalSQL.select`, `insert`, `update` and `delete` against explicitly granted ordinary application tables. StepSeal owns the transaction. A failed operation poisons the callback; only a successfully committed local transaction has a committed receipt. If the worker exits after commit but before reporting success, the host can read the receipt without rerunning that change.

## Tests and beta status

```sh
python -m unittest discover -s tests -v
```

The suite covers real subprocess exit before commit, after commit and after claim; eight competing threads; claim fencing; constraint rollback; clock/deadline handling; budget limits; receipt consistency. Tests use synthetic data.

| Evidence | Result |
| --- | --- |
| Beta source and installed wheel, Windows CPython 3.13.9 / SQLite 3.51.0 | 37/37 each |
| Beta source and installed wheel, Linux CPython 3.12.16 / SQLite 3.55.0 | 37/37 each; example passed |
| Ubuntu, Windows, macOS × Python 3.10–3.13, [CI 52553848679](https://github.com/sbtook/stepseal-sqlite/actions/runs/52553848679) | 12/12 final jobs at [`e797704`](https://github.com/sbtook/stepseal-sqlite/commit/e797704b19c76b9030de7bb9fee9366535820563) |
| Same matrix, [CI 53252966536](https://github.com/sbtook/stepseal-sqlite/actions/runs/53252966536) | 12/12 at [`89b0497`](https://github.com/sbtook/stepseal-sqlite/commit/89b049731b1632538d465a558a12e2e4a202a403) (documentation update) |

Current package version: `0.1.0b1`, beta candidate. Install from source. A GitHub prerelease and package-index upload have not been announced. The results above apply to the specific tested revisions, not production workloads. For prior results, independent review scope and reproduction details, see [Validation](docs/VALIDATION.md).

## Scope and limitations

- StepSeal is for trusted synchronous Python hosts sharing one local SQLite database. Only use its structured table capability inside a callback; do not execute model-generated code, arbitrary SQL, DDL, external API calls, filesystem operations or other connections in it. Views, virtual tables, triggers and foreign-key grants are not supported.
- It is not a distributed workflow engine or a security sandbox. It cannot guarantee exactly-once effects outside its SQLite transaction. A missing receipt or unresolved claim does not prove an external action did not occur.
- The host owns worker lifecycle, authentication, permissions, backups and clock reconciliation. If clock persistence fails or receipts are inconsistent, stop and reconcile against trusted records; never invent a receipt or treat a timeout as rollback.
- Keep the database local and private. JSON result size is capped at 64 KiB. The beta schema differs from an earlier unpublished candidate; use a fresh database. No migration or production compatibility guarantee yet.

## Contribute

Tell us about a local workflow that is difficult to resume, or report a problem with a minimal synthetic reproduction. The library stays small: see [`src/stepseal_sqlite/`](src/stepseal_sqlite), [`examples/`](examples) and [`tests/`](tests). Future priorities include clearer recovery examples, package distribution and compatibility testing; they are not promises of distributed execution.

[Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [Security](SECURITY.md) · [Provenance](PROVENANCE.md) · [MIT License](LICENSE)
