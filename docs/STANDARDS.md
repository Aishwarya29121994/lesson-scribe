# Repository standards audit

Reviewed 2026-12-06. These are project release practices, not a certification of compliance with an external standard.

## Established

- Version-controlled source, tests and documentation; runtime data and secrets excluded.
- README describes current controls and distinguishes source archives from update packages.
- Python 3.12 CI runs tests with real ffmpeg and mocked speech/network where appropriate.
- Runtime dependency versions are pinned for both fresh setup and update installation.
- CI has read-only repository permissions, a timeout and concurrency cancellation.
- Contribution, bug-report, pull-request and security-reporting guidance.
- Release checklist explicitly separates automated evidence from pending Mac tests.

## Required before stable release

- Complete and record all Mac acceptance checks in RELEASE-CHECKLIST.md.
- Owner chooses project license; none is granted by this audit.
- Owner verifies private vulnerability reporting and branch protection/required CI settings.
- Review third-party/model redistribution conditions and compatibility-checker provenance.
- Run a dependency vulnerability review and triage results; pinned does not mean vulnerability-free.
- Validate a clean Mac install, upgrade from the last deployed version and rollback.
- Archive test evidence and checksum-verified release artifacts; tag only the tested commit.

## Follow-up engineering work

Browser audit scripts need repeatable fixtures and CI integration; some cover historical controls. Formatting/linting and action commit-SHA pinning are not yet enforced. Keep these gaps visible rather than claiming every standard has been met.
