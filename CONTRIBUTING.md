# Contributing

This MIT-licensed beta candidate accepts proposed changes through the project's issue and pull request workflow when enabled. Before submitting, confirm that you have the necessary rights to contribute the material under the [MIT License](LICENSE). No production support or automatic acceptance is promised.

## Reproduce and test

Use a separate virtual environment. From the project root:

```sh
python -m pip install .
python -m unittest discover -s tests -v
python examples/local_workflow.py
```

Tests should use temporary synthetic SQLite data, not production databases, personal content or real credentials. With runtime protocol changes, add tests for transaction rollback, old claim rejection, interruption and exact recovery receipts. Keep the runtime dependency-free unless a specific justified change is accepted. Separate application behavior from checkpoint logic.

## Review requirements

- Explain the bug or use case and the smallest compatible change.
- Include a deterministic reproduction and tests. Do not claim a simulated callback or local test is production verification.
- Preserve the trusted-host, same-database effect contract. Do not add external execution, arbitrary model code or automatic blind retries under the same API.
- Note changes to stored schema, defaults, exceptions and compatibility. Any schema change requires an explicit migration/backup plan.
- Never include actual checkpoint DBs, credentials, machine-specific paths or unpublished private project source in a contribution.
- Review provenance and rights before accepting contributed code.

Public issue and pull request templates are prepared. Maintainers review each submission and decide whether to merge it. The initial [CI run 52465708051](https://github.com/sbtook/stepseal-sqlite/actions/runs/52465708051) passed all 12 matrix jobs on commit `75812e3`; later contributions need their own CI results. The beta [CI run 52553848679](https://github.com/sbtook/stepseal-sqlite/actions/runs/52553848679) reached 12/12 successful jobs at commit [e797704](https://github.com/sbtook/stepseal-sqlite/commit/e797704b19c76b9030de7bb9fee9366535820563). Independent review accepted only that fixed beta source and CI evidence; later changes require their own review and CI. No release approval or production readiness is implied.
