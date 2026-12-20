# V3 glossary

Glossary is a full project page in the left menu. `appearance/neko/glossary-workspace.html` defines markup, `static/editor-glossary.js` behavior and canonical theme.css appearance. This layout introduces no second model/API.

## Layout and controls

The toolbar provides search, import mode/file, export format/action and selected-term deletion. The list card has count, select-all, sort and ten-record pagination. The adjacent form adds/edits term, translation and multiline notes; mobile places it below the list. Light/dark share Neko tokens.

The empty state has its own SVG and working Add term (focus form)/Import file actions. No search matches has a separate message/clear action. Neither creates fake records. Explicit labels/native submit allow Enter to save term/translation while notes Enter inserts a newline. Editing retains ID. User text, including HTML, is literal; decorative icons accompany accessible edit/delete names.

## Order and selection

Recently added reverses saved aggregate order, not inferred timestamps: API supplies no creation/edit date. Saved order exactly follows API/import order. A–Z/Z–A use interface locale. Sorting changes presentation only, never server order. Search covers term/translation/notes.

Select all includes every matching result across pages. Filter changes retain selected IDs; delete count/confirmation include the complete selection. The header shows partial selection of current results. Refresh removes selected IDs deleted by another author.

## One write owner

The view uses glossary-client.js and canonical `GET/PUT /api/v1/projects/{project_id}/glossary`. PUT sends all terms with the read revision. A changed form stays bound to its base; conflict does not overwrite another author. Explicit refresh/review precedes rebasing. Switching tabs neither discards forms nor retries writes. Lifecycle tickets guard late responses.

Read failure retains confirmed list/form and exposes retry, not successful empty data. Keyboard retry retains focus after another failure; success moves it to available sorting only if the user has not deliberately focused elsewhere.

Import captures mode/revision before reading. Invalid files produce no partial write. Pending imports block incompatible edits; lost acknowledgement preserves the exact payload/revision. Export can recover the entire retained import after conflict/tab changes. JSON retains notes; CSV has term/translation only. Existing backend/project policy still controls access. [Core glossary contract](../development/GLOSSARY.md).

## Transfer format and limits

Default export is JSON; default import replaces after confirmation. JSON format is scriptneko-glossary, version 1, terms with term/translation/notes. Imported rows receive new IDs rather than trusting another project's IDs. Append preserves existing IDs/targets/notes. Literal duplicates reject the whole import without automatic merge/replacement.

CSV export is UTF-8 BOM, two quoted columns without header, CRLF. Import accepts comma/semicolon and normalizes endings to LF, retaining quoted commas/semicolons/newlines as cell text. Input limit 4 MiB, resulting aggregate at most 10,000 terms, CSV fields at most 100,000 characters. Invalid UTF-8/quoting/columns/duplicates never trigger PUT; server validation/authorization is final.

The host injects parseCsv/serializeCsv ports from docs/editor-glossary.d.ts; no separate transfer backend. Discard import/reload requires confirmation and successful GET; failed GET retains recoverable data. Changing mode during file reading does not alter captured intent. Closing/reopening invalidates late bytes before save begins.

Retained import lives in current-tab memory. Export needed data before closing/reloading. There is no new durable import journal/receipt protocol. Closing the view or discarding local intent cannot undo an already committed server write.

## Verification and historical evidence

`tests/test_v3_glossary_presentation_ui.cjs` covers real CRUD, multiline/literal notes, themes/mobile, sorting/cross-page selection, read retry and exact import retry after lost acknowledgement. Existing cases retain CAS/ACL/export/lifecycle checks; order-sensitive tests choose Saved order.

The 6 October 2026 record reports 15/15 new flows across Chromium/Firefox/WebKit,18/18 existing Chromium scenarios,8/8 CSV/client cases and strict types PASS. The older regression run preceded the final read-indicator fix, covered by the final three-engine flows. Search-icon spacing/raw-key checks caught an overriding toolbar padding rule; it was removed rather than weakening assertions. Historical logs/screenshots/commands/hashes remain under .artifacts/v3-ui-refinement and the original archived guide. No full app regression or private user data was used in that scoped redesign acceptance.
