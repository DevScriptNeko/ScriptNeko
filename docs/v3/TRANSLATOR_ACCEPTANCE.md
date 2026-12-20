# Project Translator acceptance — historical 6 October 2026 record

All layouts, source hashes, test counts and observations below belong to their
recorded checkpoint. Later UI changes removed the summary KPI cards and replaced
the old attempt-list presentation with grouped batch history and realtime
metadata invalidation. This is not current acceptance of those later changes;
see [the current Translator contract](TRANSLATOR.md).

Verified on Windows 11, 2026-10-06, using the real V3 application and isolated fixture on `127.0.0.1:20245`. The fixture uses temporary synthetic data and stopped provider workers; it does not connect to the user's installation, port 20133, paid AI providers, or private project data. Chromium and WebKit ran with one worker, no retries, and the existing 60-second case timeout.

## Table and attempt-history refinement at that checkpoint

The `tlumaczenie.png` refinement adds four real administrator KPIs, a responsive file table, search/status filtering, 10/25/50-row pagination, page selection, real sequential selected-file commands, row actions, and a separate actual attempt-history panel. Members retain an accessible read-only file view with their two real KPIs. There is no invented live event stream, log clearing action, provider output, or unavailable administrative metric presented as a successful zero.

**13 cases × Chromium and WebKit passed in one focused run: 26/26, zero skipped/flaky cases, 501.4 seconds including fixture startup.** This is the Translator module's scope, not a repeated whole-application regression. It preserves all ten baseline scenarios below and adds three substantive cases:

| Added case | Actual evidence |
| --- | --- |
| Pagination and selected-file operations | Import/finalize a dedicated project, accept 21 additional sources through canonical document sync, display all 22 files across pages, select files on different pages, issue two distinct canonical creation commands, preserve the unrelated file, pause/resume a real selected job, and clear the entire selection. |
| Retained per-file command and deliberate paid actions | Abort the real creation response after its server receipt; reload during a catalogue 503; replay the identical stored destination/operation without discovering a newer job; confirm cancellation, reject a costly restart without mutation, then explicitly confirm an actual new job. |
| Real attempt history and read ownership | Read 25 actual fixture database records through the canonical 20-row API pages; verify IDs/order, error and received-response filters, retained same-scope snapshot after 503, clearing on a changed scope, explicit retry, and an ignored held late response after changing files. |

The history fixture seeds synthetic attempt records against a job/batch created through the real submission API. It identifies this database setup in the artifact-only fixture wrapper. Provider workers remain stopped. This verifies actual API reads, presenter ownership and command receipts; it does not claim a paid provider execution.

After that 26-case run, presentation was checked without repeating unaffected protocols. A fresh WebKit geometry run passed **1/1**. The final hidden-at-zero selection bar and wrapped Polish headings then passed **2/2** focused WebKit cases (pagination/selected commands and history/geometry). Final inspection exposed that an already loaded history snapshot needed immediate re-rendering when the interface language changed. The presenter now locally re-renders its accepted read-only records and error state; it does not issue a new read just to translate labels. That final history case passed **1/1**, retaining all previous assertions and adding Polish labels/retained record IDs during a 503.

| Refinement run | Result | Receipt |
| --- | --- | --- |
| First three new cases × two engines | 2 passed, 4 failed | `.artifacts/v3-translator-refinement-first.log` and `.json` |
| Selected corrections × two engines | 3 passed, 1 failed | `.artifacts/v3-translator-refinement-corrected.log` and `.json` |
| All thirteen module cases × two engines | **26 passed** | `.artifacts/v3-translator-refinement-final.log` and `.json` |
| Explicit table/mobile geometry, WebKit | **1 passed**, 24.1 s | `.artifacts/v3-translator-refinement-geometry-final.log` and `.json` |
| Pagination plus localized geometry/history, WebKit | **2 passed**, 33.8 s | `.artifacts/v3-translator-refinement-localized-final.log` and `.json` |
| Final localized snapshot/error owner and geometry/history, WebKit | **1 passed**, 19.5 s | `.artifacts/v3-translator-refinement-locale-owner-final.log` and `.json` |

The first new-case failures were explicit harness mistakes: the fixture attempted to reinsert an already prepared batch at position zero, and a test closed an already-open More menu. The next failed sample read the job before the real aborted response had completed. Corrections reuse the actual prepared batch, inspect native menu state before opening it, and wait for the exact request/abort completion. They preserve the original IDs, real mutations, isolation, confirmations and recovery assertions. No timeout or retry was increased. Historical failed logs/traces/images remain intact.

Every module case asserts zero uncaught browser page errors. Final visual measurements cover English 1440/360 px and Polish 1440 px in both themes: no horizontal document overflow, all visible buttons/selects/search/menu controls at least 44×44 px, table contained in its card, desktop rows at most 80 px, and desktop text ranges contained in each column. The latest measured results are:

| Layout | File card / table width | Row height | Smallest control / page-selection target |
| --- | --- | --- | --- |
| Desktop 1440, EN/PL, light/dark | 705.44 / 667.44 px | 55 px | 44×44 / 44 px high |
| Mobile 360, EN, light/dark | 325 / 299 px | 255.5 px file card | 44×44 / 44 px high |

Final screenshots were inspected from `.artifacts/v3-translator-refinement-locale-owner-final/test_workspace_translator_-b1ce1-le-responses-in-both-themes-webkit/`:

- `translator-table-light-1440.png` and `translator-table-dark-1440.png`;
- `translator-table-light-1440-pl.png` and `translator-table-dark-1440-pl.png`;
- `translator-table-light-360.png` and `translator-table-dark-360.png`.

The reporter stores six `translator-geometry-*.json` attachments. Decoded current copies are in `.artifacts/v3-ui-refinement/geometry-current/`. After these passing fixture images, the integration owner reduced the progress column from 16% to 12%, giving its remaining width to the last-update column so the full Polish label fits without splitting a word. That final CSS-only correction has separate integration-owned live geometry/screenshots; the fixture images above explicitly precede it. It does not change commands, table containment, file selection or data. Earlier pre-refinement and pre-accessible-caption screenshots are historical; they are not the current layout receipt. All source/test/artifact changes described here belong to V3; the old installation and user's data were not modified by these fixture runs.

Focused strict `checkJs` passed again after the final owner change. Owned source SHA-256 at `2026-10-06T19:59:00+02:00`:

| File | SHA-256 |
| --- | --- |
| `static/workspace-translator.js` | `BE0DE50B9DEA00C81A0454D780B3A9EAEDAA45E745A8E21C9A5F25C9EB389855` |
| `appearance/neko/translation-workspace.html` | `0FCBE5648518266F822A467D68531AF86B6AC689B64886010577D998187B2BA7` |
| `docs/workspace-translator.d.ts` | `F8C7CA0A9959420F18C1EF929A3AE7516AA4C0DFF30AF392BB629D71E067B801` |
| `tests/test_workspace_translator_ui.cjs` | `CB3F877FBCB36C9C1953DAE02CFC8373892181D6D6EFFFD8C921E9635C547B22` |

The canonical theme/localization fragments were merged by the integration owner. This scoped receipt does not claim a new full-app/browser/backend gate or packaged installer receipt for these latest bytes.

## Historical baseline accepted scope

Ten cases have accepted Chromium and WebKit evidence: **20 case/engine combinations**, collected through focused runs rather than a repeated full application suite.

| Case | Evidence |
| --- | --- |
| Real project start/pause/resume, lost ACK and reload, unrelated project isolation, search/status filters | Initial acceptance run, plus final WebKit visual rerun |
| Member read-only files, correct editor file/content, no administrative jobs read or queue mutation | Selected corrections run; repeated successfully in recovery run |
| Failed project read, explicit retry and late response after leaving the tab | Initial acceptance run |
| Retained other-project command blocks this project's controls and preserves its destination | Initial acceptance run |
| Pause while the original start manifest response is held; retain and finally confirm that same start operation | Initial acceptance run |
| Reset through the real job API; render the newest job and accurate active totals | Selected corrections run; WebKit also passed initially |
| New accepted document absent from the editor cache, including catalogue R1 superseded by real public refresh R2 | New catalogue run |
| Actual document-read failure keeps Translator open and displays an opening error | Recovery run |
| Owned pending start can confirm its exact operation during a catalogue 503; fresh commands remain blocked | Recovery run |
| Lost ACK of a real running-job pause: exact replay remains available with `cancel_requested:true`, then new resume waits for a safe stop | Recovery run |

The new-document case writes a synthetic source, invokes the canonical `/import-plans` and `/import-plans/{id}/apply` APIs, then selects it through Translator. It asserts the actual file key, `submission-unit` and `Synthetic submission` content. It holds the editor's first catalogue response, completes `ScriptNekoEditor.actions.refreshFiles()` through the same public owner, and releases the superseded response. At least three catalogue reads verify the owner's guarded retry; it does not accept a changed filename with old content.

The running-worker case seeds the isolated job from `queued` to `running` through an artifact-only fixture helper, then uses the real pause API and durable receipt. It verifies `affected:1`, `paused:0`, `pause_requested:1`, unchanged operation/revision on replay, and metadata change only after acknowledgement. Completion of the simulated call is explicitly fixture-owned. This proves command and UI recovery, not execution against a paid provider. The older main case additionally uses a marked read projection to exercise the public boolean stopping presentation.

## Historical baseline receipts and retained failures

All paths below are relative to the V3 repository. Historical failed outcomes remain unchanged.

| Run | Result | Receipt |
| --- | --- | --- |
| Initial six cases × two engines | 9 passed, 3 failed | `.artifacts/v3-workspace-translator-acceptance-final.log` and `.json` |
| Member and newest-job corrections × two engines | 4 passed | `.artifacts/v3-workspace-translator-selected-final.log` and `.json` |
| Five selected opening/recovery cases × two engines | 8 passed, 2 failed | `.artifacts/v3-workspace-translator-open-recovery-final.log` and `.json` |
| Real accepted import plus superseded catalogue × two engines | 2 passed | `.artifacts/v3-workspace-translator-new-catalogue-final.log` and `.json` |
| Final WebKit main flow and mobile themes | 1 passed, 27.8 seconds including fixture startup | `.artifacts/v3-workspace-translator-visual-final-executed.log` and `.artifacts/v3-workspace-translator-visual-final.json` |

The initial member assertions targeted a hidden desktop metadata label in the mobile layout. The correction preserves real selected-file and translated-content assertions using the published file identity and visible mobile control. The initial newest-job failure sampled before the asynchronous start manifest was confirmed; its correction waits for the matching real HTTP completion before inspecting the job. Neither correction extends the timeout or weakens mutation/authority expectations.

The two opening failures in the recovery run correctly exposed incomplete test setup: the source helper had created a raw file but had not accepted its dialogue import, so the editor displayed a legitimate empty document. The corrected test explicitly accepts the actual import and retains the original unit/content expectations, with the additional superseded-read race. The failed logs, screenshots and traces remain available.

An early visual command using an anchored grep selected no tests; `.artifacts/v3-workspace-translator-visual-final.log` retains that command error. The subsequent `-executed.log` and JSON contain the actual passing test.

## Historical baseline mobile inspection

The final WebKit screenshots at 360 px are in:

- `.artifacts/v3-workspace-translator-visual-final/test_workspace_translator_-f6681--other-project-stays-queued-webkit/translator-light-360.png`
- `.artifacts/v3-workspace-translator-visual-final/test_workspace_translator_-f6681--other-project-stays-queued-webkit/translator-dark-360.png`

Both images were inspected. The KPI labels and values occupy separate rows without overlap, the search and job-status controls use the selected theme, actions and filenames fit the viewport, and the test asserts no horizontal document overflow in both themes. Earlier screenshots before the KPI/control CSS correction are historical evidence, not the final visual receipt.

## Historical baseline source and types

The owned module passed focused strict `checkJs` verification:

```powershell
node node_modules/typescript/bin/tsc --allowJs --checkJs --strict --noEmit --target ES2022 --lib ES2022,DOM static/workspace-translator.js
```

SHA-256 at completion, `2026-10-06T18:54:02+02:00`:

| File | SHA-256 |
| --- | --- |
| `static/workspace-translator.js` | `C397D4F37E6914EA9356E23956D3CB8BA4534A9CE6219ABDAD1187B08C62A8C0` |
| `appearance/neko/translation-workspace.html` | `6A03FC8238BA220058360BAEDEC9DB0BFED7F6294DE00CDC66D2E746E8DD110A` |
| `tests/test_workspace_translator_ui.cjs` | `6508C83A0A7E0B9C1028FA02E55D304B482205199CDDB51ED55AA7DB81B23F21` |

These historical receipts closed the initial scoped Translator implementation. The later refinement within that historical stage is recorded above. Neither stage claims a repeated full browser/backend regression, packaged installer acceptance for its latest bytes, or provider integration execution.
