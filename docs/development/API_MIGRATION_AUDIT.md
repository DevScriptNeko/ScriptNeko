# API migration and application-boundary re-audit

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.


Audit date 2026-10-01, base 0139f03 after M06/image acceptance. Historical finding: **the application had not fully adopted one current contract**. Old domain routes were removed, but 7 plugin/theme host operations retained older URLs/weaker write semantics and one live statistics client called a removed route. Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Method and counts

Release allowlist inventory; references reviewed in 348 first-party production Python/JS/HTML files, excluding minified vendors, private data/historical translator. Tests/examples/schemas/tools examined separately as consumers/contracts. Actual fresh-app url_map/OpenAPI comparison, no 20133. E00 base 35b11cd had 155 decorated operations: 137 no longer registered, 18 retained (7 host APIs, 9 pages, 2 asset endpoints). This is not every historical indirect route or executed-function coverage. Nine searched URL candidates yielded 8 legitimate login/v1/blueprint fragments and 1 actual statistics bug. Architecture 292 modules 0 violations. Static searches cannot resolve arbitrary dynamic URLs/external plugin code; not full pentest, performance test, all-line review, full regression or device acceptance.

Actual surface: 141 Flask rules, 163 method/path operations excluding HEAD/OPTIONS: 143v1,7 non-v1 host APIs, 9 pages, 3 asset routes, 1 deliberately minimal public health. Old host operations were settings GET/plugin POST/default POST/catalog GET/actions POST and appearance-settings GET/POST. Project actions passed folder-based project while core used IDs. Socket.IO presence/account subscriptions are middleware outside url_map; device HTTP/SSE already used local-device v1, with folder handshake then response project ID.

## Findings and dated remediation

AH01 high: plugin settings could publish after access revocation. H01 added publication reauthorization, per-resource revisions and atomic receipts; local/team tests verified 401 after deactivation/403 after access loss. AH02 high: silent overwrite of newer settings; H01 and H02 introduced conditional plugin/theme writes. AH03 medium: statistics called a removed endpoint; client corrected. AH04 medium: incomplete/partly stale HTTP specification; contracts/checker updated. AH05 lower priority: remaining large controllers are maintainability work, not proof of a functional defect.

H02 alone did not close the 7-route migration. H03 later removed all 7 old operations without aliases, put project IDs in action URLs and reached 151v1 APIs/zero checker host exceptions. [HOST_API_V1](HOST_API_V1.md) records that contract. H04 remained pending at this document's intermediate update; its subsequent [acceptance](H04_RESULTS.md) is separate evidence. M06 must not be retroactively described as proof that all writes already shared one contract.

## Evidence and limits

Preserve versioned SDK/Format/native contracts, real page/assets entry points, current authorization, canonical writer and public examples. Planned sequence: H01 plugin administration, H02 theme selection, H03 route/SDK migration, H04 combined local/team/client/contract gate. HTTP inventory tool creates/closes its own temporary app and reports category/method/path/function/file/line/schema. Private source-review, coverage-before/final, behavior-confirmed and statistics-before/after logs retained. Earlier behavior log contained wrong-table/missing-Plum fixture failures and is not finding evidence. Initial E00 parser missed app.py BOM; final inventory uses utf-8-sig. See [PLUGIN_ADMINISTRATION](PLUGIN_ADMINISTRATION.md), [APPEARANCE_SETTINGS](APPEARANCE_SETTINGS.md), [progress](../implementation/PROGRESS.md).
