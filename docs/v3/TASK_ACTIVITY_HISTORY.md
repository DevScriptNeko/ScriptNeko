# Task change history

The task detail view uses the history card in the supplied
`Historia zmian w ScriptNeko Editor.png` as its presentation reference. The card
shows recorded author names with initial avatars, localized action chips,
changed fields, dates, and expandable saved values. It retains the task
discussion, metadata, checklist, attachments, CRUD and command receipt owners.
The reference guides layout; this is not a pixel-perfect reproduction or a
claim of a complete application regression run.

History comes from the existing canonical project/task activity endpoint:
`GET /api/v1/projects/{project_id}/tasks/{task_id}/activity`. Its OpenAPI contract
is in `schemas/tasks.openapi.json`. There is no replacement read model, DB
migration, import of artificial events, or additional writer.

| Query | Meaning |
| --- | --- |
| `limit` | Existing 1–100 bound; the UI offers 10, 25 and 50. |
| `offset` | Existing numeric offset or `last`; absent means `last`. |
| `q` | Up to 200 characters, trimmed; literal, Unicode case-insensitive search of recorded usernames and decoded scalar change values using the connection's existing deterministic casefold function. Control characters are rejected. `%`, `_`, quotes and backslashes are ordinary search characters. |
| `user_id` | Positive account ID or `anonymous`; absent means all actors. |
| `since` | Inclusive UTC timestamp, exactly `YYYY-MM-DDTHH:MM:SSZ`. |
| `until` | Exclusive UTC timestamp, in the same format; it must follow `since`. |

The current project ACL, task lookup, filtered total, aligned page and author
facet share one read transaction. Rows retain ascending activity IDs; `last`
selects the final aligned page containing the newest records. Numeric offsets
clamp to that page after a filter changes the result count. Search/user/date
filters are combined in the database for both `COUNT` and row selection. An
empty result displays `0–0`; it is distinct from a failed read. Unknown or
repeated query parameters, invalid dates, and `around` return 400.

`authors` contains the entire authorized task's recorded authors, independently
of filters and pagination, with the latest recorded name per account ID. The
existing foreign-key policy turns deleted account IDs into NULL; the anonymous
filter explicitly groups guests and removed accounts. Table rows preserve each
event's literal recorded username. Filtering never exposes another task's
authors or bypasses current access checks.

Date controls select local calendar days. The browser converts the start of the
first day and the start of the day following the last to UTC. This includes the
whole local last day and respects daylight-saving changes; it does not assume
that every day is 24 hours. Reversed or unrepresentable drafts do not send a
request or replace the last applied filter. The caption marks an applied date
filter; clearing restores the full date range.

Details show only the data that the existing activity writer recorded. Metadata
changes contain `before`/`after` values. Creation records the title. Description
changes contain a 240-character preview, total length and SHA-256 instead of
the full revision text. Reply events contain their real comment ID, with a hint
that the text belongs to Discussion. Attachment events contain the recorded
filename/size/ID. The UI does not reconstruct missing values or substitute a
reply body into its audit entry. Values are rendered as literal DOM text.

Read rendering checks the task identity, detail generation, activity request
sequence and editor lifetime. Search invalidates the previous request before
its short debounce. Filter changes clear stale rows and the old count while
loading. A previous filter/task read or a response from before suspension
cannot overwrite the newer view. Returning to the same task preserves applied
filters; opening another task resets to its newest ten records. Explicit refresh
keeps the selected page mode, including `last` for the newest page. Read filters
do not modify task revisions, operations or retained commands.

The date and change details controls use native accessible disclosure elements,
close with Escape or an outside click, and restore focus to their summary on
Escape. On mobile the same table rows become stacked entries, keeping the real
column data, and filters/pagination wrap without page overflow. Theme colors
come from the existing violet, green and blue light/dark tokens. Text is
registered in the existing `v3` namespace across the current 50-language
catalogue; the historical presentation checks below exercised PL, EN and KO.

Scoped release receipts and original failed attempts are recorded under
`.artifacts/v3-ui-refinement/`. Fixtures use port 20244 with temporary local
data. No live project, V2 data, or paid AI provider is involved. The release
receipt lists final commands, actual counts, source hashes and screenshot paths.

The recorded scoped backend run at that implementation checkpoint passed 21 checks: ten new filter/ACL/schema/date
checks across local/team profiles and eleven existing Tasks V3 checks. The
Chromium run passed ten UI scenarios, including seven history scenarios and
three existing task CRUD/receipt scenarios. After the final separate-card CSS,
the presentation scenario passed in Chromium, Firefox and WebKit with geometry
checks at 1660, 390 and 320 pixels in light/dark themes and PL/EN/KO checks.
There are twelve distinct accepted title/engine pairs and thirteen successful
final executions, because Chromium presentation was run twice. One initial
Firefox presentation attempt failed at the five-second actual-title assertion;
the unchanged fresh single-case retry passed. That failure remains in its
original report, and its cause is not presented as an established product defect.

Final screenshots, reports and the exact source freeze comparison are in
`.artifacts/v3-ui-refinement/task-history-receipt.json`; the concise proof and
commands are in `task-history-proof.md` in the same directory. The scope freeze
covers the ten owned source/contract/test/artifact files and the 74 integrated
history CSS rules. The shared stylesheet later changed outside this scope; its
complete file hash is recorded separately rather than claimed unchanged.
