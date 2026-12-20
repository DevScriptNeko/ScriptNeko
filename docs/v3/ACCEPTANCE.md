# V3 functional acceptance — 6 October 2026

Historical English summary prepared on 26 October 2026. Original `docs/v3/ACCEPTANCE.md` is retained in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, original-file SHA-256 `16682a75b7744aa8b91d5f9065bd3d40e673e4f12fb3b8f423d7cef8bb917f79`. This records its dated implementation and evidence, not current release acceptance.

The original V3 checkpoint used Windows 11/CPython 3.14.3/Tk 8.6.15/Node 24/pnpm 11.19/Playwright 1.63 with synthetic fixtures. The separate older checkout's 1,096 source files were unchanged. No paid model/public tunnel/private server 20133 was used.

Recorded backend: 2,183 PASS/9 SKIP before a later HTML-address guard; JavaScript 330 PASS; identity 13 plus 65 related access tests; strict types/architecture/theme checks; synthetic release smoke and candidate 3 installation. Scoped task/configuration/parser/preset/preview/multiuser/theme/glossary/startup/account/review/diagnostic/collaboration checks were recorded separately with actual source snapshots.

## Failures retained

The first inherited full Chromium run completed 692 cases: 634 PASS/58 FAIL/0 SKIP/0 flaky (54 failed/four timed out), not a clean run. The report retained every failure plus later scoped confirmations rather than relabeling that run. The workspace matrix initially had 101 PASS/one WebKit asset failure; the same case passed on a fresh fixture. A multiuser attempt initially saw ERR_NETWORK_CHANGED after a committed comment; a separate unchanged fresh run passed. These are distinct outcomes, not 692/692 clean acceptance.

Other dated checks include six shell/dialog cases, 18 parser keyboard cases across engines plus five focused Chromium confirmations, nine theme cases/three missing-theme migrations, 20 distinct project-settings scenarios, six character-CSV/preset cases, nine glossary UI/12 unit cases and 24 preview/preset cases. Overlapping/repeated groups are not additive unique coverage.

Later localization/cards/progress/native/graphics refinements have separate reports; none inherits this gate automatically. [Installation](INSTALLATION_ACCEPTANCE.md), [localization](LOCALIZATION_AND_WORKSPACE_ACCEPTANCE.md), [cleanup/cards](LOCALE_CLEANUP_AND_CARDS_ACCEPTANCE.md), [progress/native](PROGRESS_AND_OVERLAY_ACCEPTANCE.md), [graphics AI](GRAPHICS_AI_ACCEPTANCE.md). Original exact logs, source hashes, failure mappings and limits remain archived. This is neither paid-provider/game/physical-mobile acceptance nor current package qualification.
