# GPL release remediation

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

Date: 2026-10-23. Follow-up to the [licensing audit](LICENSING_AUDIT_2026-10-23.md).
Goal: remove concrete technical/distribution blockers without dropping working
features, inventing legal permissions or publishing a release automatically.

## Work packages

| Item | Implementation | Acceptance |
| --- | --- | --- |
| XLS runtime dependency | Independently read the supported BIFF8 cell subset using the existing validated records and preserving writer; keep foreign parsers as development-only oracles | Full spreadsheet regressions, semantic edge cases, no runtime `xlrd` import |
| Patcher Corresponding Source | Embed a deterministic exact-source archive in its EXE, accessible through Info and CLI; bind it to the runtime receipt | Extract without a game/network, inspect complete build/runtime sources, reject tampering, keep external ZIP at two files |
| Application source delivery | Include explicit source/build/notices instructions in the existing source distribution; exact application sources travel with the build rather than requiring an invented website | Verify release contents and hashes, notices, source/build material and absence of private installation/game data |
| Browser preferred source | Pin upstream source commits to bundled npm versions; retain full source/build configuration, distribution archives, hashes and original terms | Offline source/distribution verifier and original static-byte checks |
| Artwork provenance | Record the owner's 2026-10-23 confirmation that logo and cat/sakura assets were made for the project/in AI conversations; bind current bytes, distinguish duplicate copies | No fabricated generation receipt or blanket claim of exclusive AI copyright |
| Production runtime | Audit an isolated production-only environment and actual selected native/license closure; never copy the old development environment | No FMOD, xlrd/xlwt or unrelated dev tools selected; pinned versions and retained notices; platform evidence labeled accurately |
| Policies and documentation | Replace resolved audit blockers with dated evidence; keep general contributor/game rights responsibilities distinct | English manual, local links, final source/license inventories and tests |

## Constraints

- Keep GPL-3.0-only as the application default, preserving third-party terms and
  existing explicit component exceptions. No unauthorized linking exception.
- Do not change imported games, production projects or credentials. No paid AI
  calls, public hosting, upload, signing or publication are part of this work.
- A source archive/owner statement is evidence of delivery/provenance, not a
  guarantee that no third party could assert rights.
- Windows and Linux native runtimes are separate platform artifacts even when
  shipped as one product ZIP. Unperformed platform acceptance stays unperformed.
- The planned offline product launcher remains a separate distribution build;
  do not rename an online bootstrap or patch installer to pretend it exists.

Private test/source receipts: `.artifacts/gpl-release-remediation-20261023/`.
