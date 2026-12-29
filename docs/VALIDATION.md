# Validation status

MIT-licensed development preview `0.1.0.dev2`. An independent review of the earlier candidate reproduced a serious SQLite automatic rollback followed by an escaped autocommit write, plus time, claim recovery, callback SQL and budget defects. This revision removes the raw-connection interface. Structured capabilities, narrowly granted ordinary tables, prepared-statement cache disabled, poison-on-error and durable callback consumption constrain the tested local workflow. The second independent review of the prior revision ended before a final conclusion. There is no passing independent verdict. This revision addresses only the ordinary clock and prior receipt consistency findings; independent acceptance is not complete.

Observed local environment: Windows, CPython 3.12.7, SQLite 3.45.3. Source and installed-wheel regression suites pass 37 tests, including constraint rollback/caught-repeat, expired clock persistence, lost claim response on real child exit 49, real pre/post-commit child exits 47/48, immutable workflow input, grant/trigger boundaries, callback retry accounting, cached receipt integrity, normalized result and bounded lock reads. Additional ordinary regressions cover clock provider failure immediately after observing an expired deadline, failed reopen and invalid request observation persistence, explicit instance hold on clock storage failure, and predecessor receipt missing/inconsistent before a later claim/callback. Demo produced three unique rows across reopening. Tests use fictional data, not production validation. No runtime packages beyond the Python standard library.

## CI plan (not yet executed)

The supplied GitHub workflow will install from a checkout, run tests and the example on Windows, Linux and macOS across CPython 3.10, 3.11, 3.12 and 3.13. It uses read-only repository permissions, exact official Actions commit pins and has no publishing job. Successful local validation does not imply the matrix will pass. The candidate also avoids calling a version-specific `set_authorizer(None)` and uses an explicit permissive reset after closing the capability; minimum-version compatibility still requires execution.

Official action version references:
- [Checkout v7.0.1](https://github.com/actions/checkout/releases/tag/v7.0.1)
- [Setup Python v7.1.0](https://github.com/actions/setup-python/releases/tag/v7.1.0)

## Reproduce

Use the commands in README. Use a fresh virtual environment and database, verify import from installed site-packages, then inspect package metadata and source allowlist. No signature or integrity attestation is implied by the presence of a package file. The repository's license is specified in [LICENSE](../LICENSE). Do not place private task history, tokens, databases or original integration code in the repository or archive. Do not treat observed fixture results as protection from malicious Python, hardware failure, filesystem corruption, or external side effects.
