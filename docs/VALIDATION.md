# Validation status

MIT-licensed development preview `0.1.0.dev2`. An independent review of the earlier candidate reproduced a serious SQLite automatic rollback followed by an escaped autocommit write, plus time, claim recovery, callback SQL and budget defects. This revision removes the raw-connection interface. Structured capabilities, narrowly granted ordinary tables, prepared-statement cache disabled, poison-on-error and durable callback consumption constrain the tested local workflow. The second independent review of the prior revision ended before a final conclusion. There is no passing independent verdict. This revision addresses only the ordinary clock and prior receipt consistency findings; independent acceptance is not complete.

Observed local environment: Windows, CPython 3.12.7, SQLite 3.45.3. Source and installed-wheel regression suites pass 37 tests, including constraint rollback/caught-repeat, expired clock persistence, lost claim response on real child exit 49, real pre/post-commit child exits 47/48, immutable workflow input, grant/trigger boundaries, callback retry accounting, cached receipt integrity, normalized result and bounded lock reads. Additional ordinary regressions cover clock provider failure immediately after observing an expired deadline, failed reopen and invalid request observation persistence, explicit instance hold on clock storage failure, and predecessor receipt missing/inconsistent before a later claim/callback. Demo produced three unique rows across reopening. Tests use fictional data, not production validation. No runtime packages beyond the Python standard library.

## Cross-platform CI (verified)

GitHub Actions [CI run 52465708051](https://github.com/sbtook/stepseal-sqlite/actions/runs/52465708051) completed successfully via workflow_dispatch at [commit 75812e3f8f92adb8604fc996ca844bef36b85225](https://github.com/sbtook/stepseal-sqlite/commit/75812e3f8f92adb8604fc996ca844bef36b85225). All 12 jobs (Ubuntu, Windows and macOS crossed with CPython 3.10, 3.11, 3.12 and 3.13) passed package installation, regression tests and the local example. The supplied workflow uses read-only repository permissions, exact official Actions commit pins and has no publishing job. This is evidence for the tested commit and workflow only; no production readiness, independent acceptance, signature, or broader OS/Python compatibility is implied. Subsequent changes need fresh verification.

Official action version references:
- [Checkout v7.0.1](https://github.com/actions/checkout/releases/tag/v7.0.1)
- [Setup Python v7.1.0](https://github.com/actions/setup-python/releases/tag/v7.1.0)

## Reproduce

Use the commands in README. Use a fresh virtual environment and database, verify import from installed site-packages, then inspect package metadata and source allowlist. No signature or integrity attestation is implied by the presence of a package file. The repository's license is specified in [LICENSE](../LICENSE). Do not place private task history, tokens, databases or original integration code in the repository or archive. Do not treat observed fixture results as protection from malicious Python, hardware failure, filesystem corruption, or external side effects.
