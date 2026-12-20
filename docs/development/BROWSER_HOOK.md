# Browser hook index — M04t

`GET /api/v1/projects/{project_id}/hook-index` returns every project entry for
matching text received through Luna's local WebSocket. It includes empty
targets and source=target. This is separate from translated-only
[device hook lookup](HOOK_LOOKUP.md), without its cursor/token.

## Access and data

The endpoint belongs to DialogueQueries and uses project_session plus access
checks in the same transaction as [dialogue reads](DIALOGUE_QUERIES.md).
Administrators, current members and authorized guests with the current password
have access. It works in local/team; device bearer credentials do not replace
a session. Every page rechecks the account/grant/password.

Each entries row contains exactly id, document_id, file_key, unit_order, speaker,
source_text, target_text. Document IDs come from the catalog. Ordering is
file_key, unit_order, id; the last field breaks ties. GET neither filters to
translated entries, synchronizes disk nor mutates DB.

Result fields: success, project_id, entries, total, limit, offset, snapshot, next_offset.
Only limit 1–500, offset and snapshot parameters are accepted; offset>0 requires
a snapshot. Unknown/repeated query parameters produce400. The snapshot uses
the V10 clock and binds project/query kind. A data change between pages yields
409; the client discards the whole result and restarts at most once. Another
conflict shows an error rather than mixing rows. ACL checks are independent
of snapshots. Cache-Control: no-store; SQLite failure returns generic503 without DB details.

[OpenAPI](../../schemas/dialogue-queries.openapi.json), HookIndex schema.
First page:`/api/v1/projects/<id>/hook-index?limit=500&offset=0`.
Later requests use the server's next_offset/snapshot.

## Client and lifecycle

hookLoadIndex uses projectApi and existing ScriptNekoDialogueQueries.collect.
It publishes only a complete page set. A generation number blocks responses
from earlier enable/refresh cycles. Invalidation clears entries, exact/ASCII
maps and history. Denied access/errors never restore the old index.

Local save, batch, Socket.IO entry_updated, sync/import and reconnect request
refresh. A 150 ms debounce coalesces local acknowledgement/echo and batch events.
Socket.IO disconnect clears the index; reconnect performs an authorized read.
After error, disable/enable the hook to retry. Disable logically invalidates
in-flight requests; it does not claim server-side read cancellation.

While loading, only the newest game message is retained. Matching begins after
snapshot publication; error/disable clears pending text. When another file reads
slowly, the hook fetches dialogues before changing view, then checks generation
and manual navigation. Late responses cannot switch files after disable/newer navigation.

Existing JS matcher rules/source-target switches remain. Matching also supports
navigation, diagnostics and UI history. The existing separately tested collector
is reused without copying Python matching or duplicating pagination. The index
still holds the entire project in memory; pages bound requests, not total browser
memory. There is no server replay of game text.

## Migration and verification

`/editor/{folder}/api/hook_index` and db.editor_get_hook_index were removed
without aliases. Refresh the editor after a host update. No SQLite, token or
public-SDK migration. selfbuild.py still uses separate M04 s API.

test_browser_hook covers local/team, complete ordering,1007 entries/3 pages,
conflicts after save/import, guest password/change, revoked membership, foreign
project, bearer without session, queries/limits, schema and DB failure.
test_browser_hook_ui uses actual API/synthetic Luna text for source/target,
untranslated entries, save/refresh, stale replies, denial, disable during navigation
and newest-message handling during reload. No game or Luna installation is
launched. [Results](../implementation/PROGRESS.md).
