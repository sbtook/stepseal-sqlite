# Security policy

## Scope

StepSeal SQLite is a library for a **trusted host** and local, same-connection SQLite operations. The revised candidate uses a pre-granted structured LocalSQL capability, not a raw connection, to reduce accidental misuse. It is not a sandbox, authentication/authorization layer, or protection against arbitrary Python callbacks. Protect the database file and backups; keep claim tokens within the trusted host. Never put external effects into the local-effect callback. Unknown execution must remain unresolved until independently reconciled; a timeout is not proof of no effect.

## Reporting

No active monitored security contact or response commitment is claimed. If GitHub private vulnerability reporting is enabled, use the repository's Security tab to report a concern privately. Otherwise do not post secrets or reproducible sensitive exploit details in a public issue; request a private contact first through the project's established maintainer channel.

A useful report includes the tested version/platform, safe fictional reproduction, expected and observed behavior, affected transaction or receipt boundary, and proposed mitigation, if known. Remove database contents, credentials, claim tokens and personal identifiers. No response SLA or formal support promise is made yet.

## Supported versions

`0.1.0b1` is a beta candidate with no formal security-support commitment. The fixed beta source and CI evidence were independently reviewed; see [Validation](docs/VALIDATION.md) for the exact commit and scope. Passing tests and source review do not provide sandbox guarantees, production security assurance, migration compatibility or a support commitment.
