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

Issue and pull request templates are available in the repository. Maintainers review proposed changes case by case. See [Validation](docs/VALIDATION.md) for tested commits, CI evidence and the scope of independent review; new changes require their own checks. No release or production approval is implied.
