# Candidate 3 Windows installation acceptance

Historical English summary prepared on 26 October 2026. Original `docs/v3/INSTALLATION_ACCEPTANCE.md` is retained in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, original-file SHA-256 `cecbb42131da23d7f84ca2fc8846a349befaee86f2cf21d6d039796ed1034fa3`. This records its dated implementation and evidence, not current release acceptance.

On 6 October 2026 candidate 3 was installed in a fresh directory using real Windows PowerShell 5.1 and Install.ps1 desktop+Gemini. It returned 0; its own interpreter verified all 1,147 manifest files/import provenance and five flows: smoke, operations, recovery, restart-local, restart-team, all PASS. Operations contained 12 tests, recovery 21. No copied venv/private data/paid model/tunnel/game was used; owned processes were closed.

Package: 3,875,365 bytes; SHA-256 `2bf5de1b95bef764055aec8daf4ffba9acf40a1421b47c4b9faa21b276ca3643`; RELEASE.json hash `c3ad74c72eaf93cac8595226ef406dc67ce40e75d88a34a4d8f22f9f1b635910`; version 0.1.0.dev0. Archive written 12:21:38 UTC, installer ended 12:23:22, receipt 12:27:55. Later documentation/test-only refinements did not mutate this archive.

An earlier verifier invocation accidentally used the source-checkout script without RELEASE.json and stopped at FileNotFoundError before tests. The corrected invocation used the extracted package script and produced a separate five-flow receipt; that failed preflight was never counted PASS. Candidate 2 remains a separate historical artifact. This was an online source-bootstrap installation, not the later offline EXE; no current licensing decision is inferred from its then-deferred status. Full browser acceptance is [separate](ACCEPTANCE.md).
