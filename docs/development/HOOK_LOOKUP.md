# Hook lookup — M04 s

Luna selects saved dialogue translations; it calls neither AI nor translation
memory. [OpenAPI](../../schemas/hook-lookup.openapi.json),
[public client](LOCAL_DEVICE_SDK.md),[pairing](DEVICE_CONNECTIONS.md).

## HTTP and identity

Every request requires `Authorization: Bearer <credential>` with scope hook and
`X-ScriptNeko-Device-API: 2`. Local profile/direct loopback only, no forwarding/
proxy headers. SDK allows numeric addresses; host filter also permits localhost.
Cookies grant no access. Shared DeviceCredentials rechecks current account,
password, grant/token generation every request.

1. GET /api/v1/local-device/projects/{project_id}/hook/handshake resolves the
   catalog ID and returns success, api_version, server_id, project_id, actor_id after
   authorization. Client checks the exact pairing ID.
2. POST /api/v1/local-device/projects/{project_id}/hook/translate accepts only
   `{"text":"Hello world"}` JSON: string≤10000 characters, including empty.
   No query or alternative GET carrying text.

Matched response (the result is example Polish translation data):

```json
{"success":true,"result":"Witaj świecie","match":"exact","similarity":1.0}
```

No match: success=true, result=original, match=none, no similarity. All no-store.
400 invalid version/query/body/limit;401 missing/invalid credential/project;
403 profile/connection;503 stopping host/unavailable DB. No SQLite details.
Duplicate/unknown query parameters rejected.

## Owners and matching rules

- domain/hook_matching.py: pure index/matcher, no HTTP/DB/runtime.
- services/hook_lookup.py: per-project locks/cache/history per runtime. Injected
  load_pairs(folder)/changed(folder). translate/snapshot/invalidate share project
  lock; concurrent calls never build duplicate indexes.
- adapters/persistence/hook_pairs.py: canonical project/document catalog reads.
  Nonempty source/target only, target≠source, ordered file_key/unit_order.
  NativeReads gets ID/current index from service snapshot and current text/
  revision/document ID through EditUnitOfWork.
- adapters/native_events.py: owned condition/invalidation counters shared by hook/
  overlay SSE. Runtime wakes waiting streams during shutdown.

Preserved matching: NFKC, remove control/whitespace characters, source or target,
case-sensitive. ASCII candidate allowed if non-ASCII-stripped query retains
at least max(4, int(0.6×length)) characters. Unicode hit score1; ASCII0.99/fuzzy.
Further shortlist uses trigrams/length:≤32 trigram samples/form,10 posting lists,
≤240 Levenshtein candidates. Fuzzy threshold0.82; history chooses candidates
within0.05 of best. Response similarity reports best shortlist score as before.

Duplicates use≤6 previous same-file matches. Ties choose nearest to previous
index, then lower index. No match changes neither cursor nor history. New-index
hits wake native; repeated same index emits no redundant signal. Entry saves/import
apply invalidate index/history and wake native. Cache is lazy/nonpersistent;
new processes rebuild from DB.

240 bounds comparison count, not response time: Levenshtein remains text-length
dependent. Migration changed neither fuzzy quality nor rules. Browser index
has separate all-entry semantics, including untranslated; M04t moves it to
[/hook-index by project_id](BROWSER_HOOK.md) without old aliases.

## Client and migration

Constructor makes no network request. First translate performs authenticated
discovery; later calls reuse remembered project_id. Discovery must have valid
version, positive actor_id, installation/project UUIDs. Invalid response/transport/
HTTP status silently returns original and clears connection state; next call
rediscovers. No automatic current-dialogue retry or guessed IDs. No match always
returns input. Response≤1 MiB; streams close even on HTTPError. Individual timeout
0.1–10 s; first translation makes2 requests. Token/text excluded from URL; no logs,
proxies or redirects.

Removed old GET/POST `/editor/{folder}/api/hook_translate`, root local_devices.py,
LOCAL_API/filter bypasses, old editor_bp helpers/cache/state and
db.editor_get_translated_pairs. **Redownload selfbuild.py after host update.**
Old downloaded clients call removed routes and return original. K03 requires
device API 2/tokenv2; old tokens rejected, redownload client.
[Migration](LOCAL_DEVICE_SDK.md).

Tests compare matcher behavior before/after extraction, duplicates, Unicode/ASCII/
fuzzy,3000-entry shortlist, isolation/cache/concurrency, HTTP ACL/body/bounds/retired
routes, schemas on actual responses, both SDK/generated clients against temporary
server and save→cache/cursor/native linkage. [Full results](../implementation/PROGRESS.md).
Actual games/specific Luna embedded Python require separate environment acceptance;
tests launch neither games nor private projects.
