# Functional audit: Windows and Linux

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.


**Planned executions recorded with known exceptions — updated 25 October 2026. This is not final release acceptance.**

Tests use disposable projects and synthetic fixtures. Production accounts, databases and games were not modified.

## Recorded results

| Layer | Windows | Linux | Evidence grade |
|---|---:|---:|---|
| Python: 459 modules, 5,662 case rows | 5,636 passed; 26 skipped | 5,489 passed; 173 skipped | Per-module composite, including affected-module reruns. |
| JavaScript: 89 files | 962 passed | 962 passed | Fresh complete Node runs and TypeScript checks after the empty-catalogue repair, including five new regressions. No skipped, missing or extra cases; source, private inputs and installed dependencies stayed unchanged during each run. Earlier 957-case receipts remain retained. |
| Final static gates | 15 passed again | — | Fresh run after the empty-catalogue repair: architecture, HTTP, plugins, themes, locales, inventories, lint, vendor assets, release materials and desktop runtime. All 2,677 source files, installed dependencies and binaries stayed unchanged during the checks. |
| Latest Windows owner cohort | 40 passed | — | Seven original configuration selections, captured source and dependencies unchanged. |
| Original Windows recovery selection | 79 qualified | — | 53 passed in the first five jobs, then a fresh 26-case follow-up. This was not one uninterrupted 79-case run. |
| First native WebKit selection | — | 122 passed; 26 failed; 1 timed out | All 149 observed; original failures retained. Further native assignments are tracked separately below. |
| Latest original native WebKit follow-up | — | Startup: 6 passed. Navigation: 2 passed, 5 failed. | All 13 selected identities observed with unchanged assertions and deadlines. Five navigation cases failed their empty-page-error assertions on native Fetch access-control messages; cause remains unresolved. Earlier creation13 passes and older navigation observations are retained separately. |
| Windows default browser configuration | 878 distinct cases passed across reviewed checkpoints | — | 841 clean outer results and 37 separately reviewed process-identity corrections; no missing, extra or duplicate identities. There are 855 observations before the leaf repair and a complete 23-case replay afterward. This is a composite, not one uninterrupted current-source run. |
| Authored character configuration | 11 passed | 11 passed | Full original configurations replayed after a test-only tooltip repair, with original assertions and deadlines. Windows assignments are separate from its default queue. |
| Original native Linux main configurations | — | 1,291 qualified of 1,307; all identities observed | Composite: 568 authored plus 723 main. The other 16 belong to a complete group with 14 passing bodies and 2 Windows-only window-registration failures; the whole group remains unqualified. Frozen source epochs and original failed receipts are retained. |
| Original native overlay follow-up | — | All 21 passed: Chromium 7, Firefox 7, WebKit 7 | Composite of two clean phases, 7 plus 14, after the original memory-admission halt. Original assertions, deadlines and zero retries; cleanup and clock restoration verified. |
| Same distribution ZIP, candidate 08 | Installation, runtime audit and five checks passed | Installation, runtime audit, five checks and real top-level shell launcher passed | Fresh Unicode workspaces and production environments; strict owned-process cleanup, port reuse and unchanged package/source/dependencies verified. Platform-specific skips remain explicit. |

The browser inventory contains **1,373 definitions and 1,451 required Windows configuration/project assignments**. These are inventory counts, not branch-coverage percentages.

Final Windows reconciliation covers all **1,451 required configuration/project assignments**. Each has a latest clean observation with an explicit, separately graded source compatibility review. The review distinguishes 563 fixture-epoch bridges, 326 nested-wrapper bindings, 416 historical startup-owner contexts, 27 isolated contexts and 119 additional individually reviewed contexts. The current 23-case startup replay and both complete Node962 runs support the leaf repair. These reviews add no executions or fresh-capture credits; original dates, configurations and failures remain retained. The strict capture core's narrower captured-current count is zero because the reporter chain is reviewed separately, rather than rewriting its metadata.

At the user's request, Windows and native Linux can run one independent browser configuration each in parallel. Original case and server deadlines, single-worker configurations, assertions and zero-retry rules remain unchanged. Native configurations use separate fixture ports; the scale configuration sharing Windows port 20136 is deferred. Initial admission needs 4 GiB of headroom, with 3 GiB for subsequent native groups. Earlier prelaunch rejections executed zero tests and remain recorded. The latest native browser phase closed and restored its time service to active/running/enabled, with unchanged boot and binaries.

All 739 original main Linux identities have now been observed: 723 qualified and 16 retained as an explicitly unqualified group. The total with the separate authored 568 is 1,291 qualified of 1,307. Memory-admission halts, platform-only failures and later independent follow-ups remain distinct from application passes. Tests, original deadlines, workers and zero-retry rules are unchanged.

## Feature areas checked

| # | Area | Behaviors covered |
|---:|---|---|
| 1 | Installation and paths | Locked dependencies, launchers, Unicode paths, resources, data directory, package integrity. |
| 2 | Lifecycle | Local/team profiles, startup, readiness, shutdown, restart, worker cleanup. |
| 3 | Accounts and sessions | Login/logout, passwords, CSRF, invalidation, lockout, admin/user/guest roles. |
| 4 | Access | Global/project/module permissions, denied reads/writes, guest links, sharing. |
| 5 | Projects | Creation, drafts, reopening, links, filters, settings, covers, languages, deletion. |
| 6 | Intake wizard | Files/folders/ZIP, native/store discovery, cancellation, recovery, duplicate drafts. |
| 7 | Formats | TXT/JSON/CSV/XLS/XLSX/ODS, mappings, encoding, invalid inputs, round trips. |
| 8 | Plugins | SDK manifests, profiles/codecs, ZIP/repository installation, validation, scopes, cancellation. |
| 9 | Dialogue editor | File selection, navigation, search, editing, saving, statuses, batching, conflicts. |
| 10 | Editor panels | Memory, AI, comments, history, attachments, glossary, collapse and scrolling. |
| 11 | Characters and context | Avatars, gender, tooltips, relationships, story context, mocked VNDB integration. |
| 12 | Tags and references | Dialogue/graphics tags, browsing, #/$ links and @ mentions. |
| 13 | Tasks | List/board, filters, counters, compact layout, comments, attachments, polls, linked media. |
| 14 | Graphics | Intake, grid/list, sorting, pagination, versions, originals, fullscreen, shortcuts. |
| 15 | Graphics localization | Comments/tasks, edited versions, external-editor boundary and AI tools. |
| 16 | Collaboration | Chat, pagination, unread/self messages, notifications, sound and presence. |
| 17 | Notes | Persistence, permissions, drawer spacing, resizing, collapse and layout. |
| 18 | Translation and jobs | Prompts/presets, providers, queues, logs, progress, stop/retry and budgets. |
| 19 | AI team and assistant | Roles/models, project scope, tool writes, approvals, permissions and quotas. |
| 20 | MCP | Configuration, OAuth, metadata, transport, reads/writes, cancellation and access. |
| 21 | Luna and overlay | Configuration/install state, device authority, launch settings, native theme and browser overlay. |
| 22 | Statistics | Counts, stages, team activity, dates and compact presentation. |
| 23 | Export/apply/patcher | Formats, backups, repeated apply, cancellation, graphics, custom extras and restore. |
| 24 | Appearance and localization | Dark/light themes, custom art/colors, import/export, sidebar state and locales. |
| 25 | Operations | Sanitized support bundles, health checks, backup/restore, upgrade and recovery. |
| 26 | Security regressions | SQL/XSS payloads, hostile uploads/archives/paths, SSRF, realtime and plugin boundaries. |

## Repairs and material findings

Verified repairs include repository-root cleanup protection, Fetch/Engine.IO lifecycle handling, Firefox highlight sizing, graphics review controls during pending reads, unreadable-file validation and narrow task reply controls with 44-pixel touch targets. VNDB fixture repairs now follow explicit fetch consent and conflict-reload approval; application authorization was not relaxed.

The latest repairs give the homepage status connection an explicit page owner, prevent abandoned editor startup from publishing readiness, preserve committed manual navigation over stale deep links, and finish an interrupted manual file selection after restoration. Actual-function regressions and the fresh complete Node suites pass on both OS. All six current startup scenarios also passed native WebKit. They exercise controlled persisted page-transition events, rather than proving admission to the browser's native back/forward cache. Wider browser qualification remains pending.

**Navigation diagnosis:** four current native WebKit cases recorded Fetch access-control page errors shortly after real navigation began. The affected API paths already catch rejected promises. The retained evidence does not establish an uncaught application exception, server authorization denial or root cause; these cases remain failed while a controlled browser comparison is prepared.

Two controlled comparisons completed all nine and twelve observations, including requests created inside trusted `beforeunload` handlers. They did not reproduce those four page errors. This leaves the original failures unresolved; it does not clear them.

**Remote overlay test:** a private comparison reproduced a fixture login failure and then passed the original test body with corrected login order. The former setup replaced a plain HTTP session cookie with a Secure cookie while the browser still used HTTP. The corrected run opened both authenticated editor documents, retained remote permissions and made no native OS requests. The strict extra document-cookie recording check remained unavailable in HAR/trace; its failed diagnostic receipt is preserved. The canonical fixture is updated; the original browser replay is pending.

**Homepage test events:** a closed-page ownership repair made the Socket.IO connection private. An old test still tried to call a removed global variable and failed before its final UI assertions. Both affected fixtures now inject events through the existing public transport probe, retaining their original UI assertions and exact single-listener checks. The complete 16-case failed group then passed, as did all 16 project-list cases in their original group. The latter group's outer observer failure has a separate process-ID reuse correction. These are test-only changes, not a relaxation of application behavior.

**Tooltip and settings fixtures:** full-page screenshots dismissed an open character tooltip before an image-error assertion. The fixture now reopens it through the existing click/hover interface and explicitly asserts visibility. All 11 original character cases passed on each OS. A settings keyboard test encountered two recipe checkboxes after an earlier case added a row; its focus assertion now selects the last checkbox, the actual DOM predecessor of Reload. The full original 22-case Windows settings group passed. Neither repair changes application behavior or increases a deadline.

**Empty-project rendering:** a current Windows startup test found a real race: the empty project's catalogue contained zero files, but changing language rerendered it as “No files match the filter.” The trace confirms an empty search, the all-status filter and mine-only switched off. The renderer now uses the existing translated project-empty message only for an accepted empty catalogue. Filtered nonempty catalogues and loading/error behavior keep their previous behavior. Five new regressions cover filtering, language changes, resume, cancelled reads and failures. Identical portable fixtures reproduced two failures against the old code and passed all eight tests against the repair. The complete 962-case Node suites pass on both OS. All 23 original Windows startup-group cases then passed, including the original empty-message assertion, language/restore sequence, settings save, task link and Back navigation.

**Browser observation scope:** the earlier native observer qualified the headless-shell bundle, while the directory-capability configuration can select full Chromium through its original launch options. Its original eight passing bodies had no matching live-engine observation and remain unqualified. A fresh full eight-case replay passed with positive live full-Chromium executable and mapped-library SHA/inode/device evidence against the paired 594-file manifest. The browser selection was unchanged. Retired sampling races supply no identity credit, and unknown/live mismatches remain failures.

**Native settings capture:** the original 120-second test rendering both themes and three widths timed out in a mixed workload. Its trace records 88 screenshots and successful modal evaluations until teardown; the final locator began after context closure. This supports whole-test budget exhaustion, not a demonstrated missing modal. A complete unchanged solo replay passed all 12 cases; the matrix completed 88 PNG screenshots in 109.909 seconds under its original 120-second cap. The exact CPU contribution to the earlier timeout is unproved.

**Mobile wizard layout:** the original redesign group failed at 320×740 in the light theme: the Start body needed 492 px but had 475 px. Its modal and footer remained inside the viewport. Legacy mobile `94vh !important` rules overrode the wizard's intended sizing. One mobile wizard rule now restores automatic height within the overlay's viewport inset. The theme contract check and all five unchanged original scenarios pass on both OS. Each replay records 12 layout measurements across both themes and three viewports; Linux now provides 492 px for the 492 px body in both themes at 320×740. Its full 21-case continuation also closed cleanly. Earlier Node, static and package receipts retain their original captured source and are not relabeled as new executions.

**Configuration evidence:** the durable reporter wraps an already captured author-preserving configuration. The result names the outer wrapper while its author metadata names the inner wrapper. Both identities are retained. The final reconciliation must review that chain explicitly; a metadata field is not rewritten to manufacture the stricter captured-current grade.

**WebKit import diagnosis:** a controlled comparison reproduced a Worker `NotReadableError` only with the original test network interception. A strict origin filter allowed all three same-origin Blob reads and produced the exact expected SHA-256; a different-origin request was aborted before reaching its server. The fixture guard is corrected. Production hashing is unchanged. All 13 original project-creation identities then passed the actual native WebKit replay with unchanged deadlines and assertions.

**Scrollbar dragging:** retained Windows Chromium passes exercise mouse down/move/up on the native scrollbar thumb in editor comments and project activity. This is more specific than wheel scrolling. Successful event traces were not retained; the evidence binds passing control flow, captured source and screenshots. Other engines and manual native-overlay smoothness are not implied.

**Responsiveness:** with 2,000 synthetic projects and 3,000 files, the recorded cold project-list refresh took **33.08 s**; later refreshes took 4.93 s and 6.71 s. File-list refreshes took 4.60–7.54 s and search took 187–231 ms. Functional scale cases passed their original deadlines. The slow cold refresh remains a material limitation, not a performance pass.

**Test environment:** a controlled stop/restore experiment on the isolated Ubuntu WSL instance removed repeated backward clock corrections while the additional guest NTP service was stopped; corrections returned after restoration. Individual authentication failures are not automatically attributed to this result. Temporary qualification changes are recorded and restored; application authentication remains unchanged. [Ubuntu time-synchronization guidance](https://ubuntu.com/wsl/docs/stable/explanation/time-sync/).

A later startup capture recorded a single forward wall-clock step between approximately 37 and 47 seconds after guest boot. Its provider is not established. A separate 30-second warmup now precedes the unchanged 120-second qualification window. The current phase passed all 11 included clock intervals, with a maximum wall/monotonic residual of about 2.43 microseconds. Warmup observations receive no test or qualification credit.

## Distribution acceptance

The same candidate 08 ZIP, SHA-256 `003444fc7e866f3e90d0c78a3a5c03d4929500aaa5c51e5ba4556adde0e915dd`, passed installation, runtime audit, smoke, operations, recovery, local restart and team restart on both OS. Each installation used a fresh production virtual environment and a Unicode directory. Its 50,268,910 bytes, 2,677 application members, outer manifest and ZIP integrity were verified. Both installed copies contain the repaired JavaScript with its exact expected hash.

An additional Linux08 run exercised the actual compact `sh Start.sh` launcher through bootstrap and the installed runtime: help, an uninitialized data-path query, HTTP readiness, CSRF login, process readiness, graceful shutdown, port reuse and the data-directory lock all passed. Its source, runtime, archive and installed members remained unchanged.

Candidate08 strict observers verified no remaining same-birth processes and reuse of all five recorded ports on each OS. Windows operations passed 12 cases; Linux passed 11 with its original Windows-only socket case skipped. Recovery passed 23 cases with one POSIX-only skip on Windows and all 24 on Linux. No skip is converted into a pass.

Candidate07 remains historical evidence. Its Windows observer misclassified terminated handles; its Linux observer recorded a permission error and two immediate rebind failures of unknown cause. Those failed outer receipts remain unchanged. The first Linux08 preflight also stopped before any helper/test ran; its failed gate remains recorded. Fresh08 acceptance supplies the positive current results, without backdating later cleanup or erasing earlier failures.

## Remaining findings

1. Diagnose the five native WebKit navigation Fetch/page-error assertions. Their complete seven-case group remains unqualified; no error was filtered.
2. The 16-row original native window-registration group remains unqualified; two Win32-only operations correctly returned HTTP 400 on Linux. The canonical test now declares Windows scope; original frozen failures stay retained.
3. Cold scale refresh remains slow. Functional passes do not certify performance, manual native-overlay 60 FPS, external paid services or binary licensing.

All original 1,307 main identities and the 21 overlay follow-up identities have been observed. No native browser phase remains active. Frozen-source passes, compatibility reviews and current-source focused checks remain separate.

## Limits

- Skipped branches remain unexecuted. The original audit’s local OS support and skip matrix (`../../.artifacts/full-functional-audit-20261023/python-os-support-skips-readonly-20261024T1330/MATRIX.md`) lists the exact cases and reciprocal evidence. The native destination-file symlink branch is still a shared gap.
- Browser, API, Node and compatibility reviews verify different layers; their counts are not interchangeable.
- Paid providers/image editing, public Cloudflare/ChatGPT MCP deployment, arbitrary game/editor EXEs and manual native-overlay **60 FPS** remain unverified.
- Linux means Ubuntu 24.04.5 x64 under WSL on ext4, not every distribution or architecture.
- Package acceptance used verified bootstrap caches. It does not prove a self-contained offline Windows EXE or public binary licensing clearance.
- Security regression results are not a guarantee of complete security.

The original audit’s local evidence index (`../../.artifacts/full-functional-audit-20261023/EVIDENCE_INDEX_CURRENT.md`) preserves source grades and links the retained reports without reproducing the execution chronology.

The full earlier execution chronology is preserved in the ignored audit artifacts, including original failures and abandoned preparations. This shorter report replaces presentation only; it does not replace or rewrite receipts.

## Later native continuation and source boundary

At 19:46 UTC, 1,291 of the original 1,307 Linux assignments have qualified
observations across the retained source epochs. Group 27 contains 14 passing
bodies and two Windows-only native-window registration failures; all 16 remain
explicitly unqualified as a group. Their HTTP 400 responses correctly report
that Win32 window control requires Windows. The canonical test now declares
that platform scope; the frozen audit source and original failures are unchanged.

The complete five-account group passed after its test-only Python lookup was
made portable. Both original scale scenarios and the final five-case isolation
group passed. The latest Linux scale run took 178.7 seconds to show 2,000 projects;
this is a material cold-refresh limitation despite meeting its functional test.
Closed phases restored the time service and verified owned cleanup, unchanged
inputs and boot identity. No automatic retry or relaxed threshold is implied.

These native runs use the frozen source plus the portable test fixture
(epoch `6ebb`). New language catalogs, installer binaries and UI literal fixes
are checked separately; their validation is not inferred from the older broad
Python, Node, browser or candidate08 receipts. The live state and evidence index
record subsequent progress.

## Current 30-language source: separate focused checks

The 30 host catalogs and eight first-party plugin sets passed complete structural, parameter, direction and runtime assembly checks. The final usage audit has no missing references, parse errors, diagnostics or confirmed unused keys. Windows passed 16 Node cases, 22 Python cases with one original symlink skip, eight representative layout cases and nine semantic browser cases. Linux passed the same 16 Node cases and all 23 Python cases against the current canonical files. Its initial usage group failed only because Node was absent from PATH; the complete group then passed with the existing runtime explicitly configured.

These checks do not replay the complete old audit on new catalogs. Current Linux GUI coverage for all 30 languages and native-speaker linguistic review are not claimed. The bundled patcher was rebuilt without the requested promotional link; its source/license notices remain. See `LOCALIZATION_30_PLAN.md` and the private `.artifacts/madman-planning-20261025/COMPLETION.json` evidence.
