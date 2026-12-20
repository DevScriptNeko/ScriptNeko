# Project information

M04c, 24.09.2026. [OpenAPI](../../schemas/project-info.openapi.json),
[ADR 0016](../adr/0016-project-info.md).

`GET /api/v1/projects/{project_id}/info` returns `success`, `project_id`,
`info_text`, `revision`, `source_locale`, `target_locale`, `prompt_mode`.
The project ID comes from Projects API or editor bootstrap. A read neither
changes metadata nor trims a historical description, and exposes neither the guest
password, plugin settings nor full configuration.

`PATCH` on the same path requires exactly `info_text` and `revision`.
It accepts an empty description (clearing), literal Unicode and newlines,
up to 1 000 000 characters before trimming surrounding whitespace. It rejects
other types, unknown fields and unpaired Unicode surrogates. The host's request-size
limit also applies. The response has the same shape as GET.

```js
const url = `/api/v1/projects/${projectId}/info`;
const opened = await scriptNekoApi.request(url);
const change = {info_text: draft, revision: opened.revision};
const saved = await scriptNekoApi.request(url, {method: 'PATCH', json: change});
// The next write uses saved.revision. After an uncertain result, explicitly
// retry the identical change. On 409, preserve the draft and explicitly reload state.
```

## Access and service boundary

Every operation reads current permissions in its transaction. Reads are
available to administrators, active members and authorized guests
after passing the current password gate. An active account can use the guest
gate as with other editor features. Writes require an active administrator,
even when the requested content is already saved. Existing adapters check session, CSRF and origin;
the `ProjectInfo` core imports neither Flask nor SQLite.
Project retirement yields 404; grant revocation or guest-password changes apply
on the next read without restart. No new SDK rights or plugin hook.

`ProjectInfoWork` composes existing ProjectsRepository and EditsRepository
authorization on one connection. PATCH reads current metadata
in a `BEGIN IMMEDIATE` transaction, checks its condition and changes only
`info_text`. Write/commit failure rolls back everything. Other settings,
including `_configuration`, languages and extension settings, are preserved.
ProjectConfiguration writes its own fields the same way; neither service
overwrites the other's complete old project snapshot.

## Revision and retry

The revision is SHA-256 of durable project ID / exact saved description.
It validates a value, not a history number: A→B→A restores
revision A. Updating other project settings does not conflict
with the description; response language/preset fields are outside the write condition.

If the requested trimmed content already matches the stored value, the server returns
current state without writing, even with a stale revision. This allows retry after a lost
acknowledgement. If content differs and the revision mismatches, it returns 409.
There are no operation tokens, receipt tables or information history: setting
one value is idempotent and emits no side effects. Retry does not
confirm the date/author of a past operation; it confirms the current requested value.
It cannot revert later, different content without a fresh read.

## Interface behavior

The form retains its read revision until success or explicit reload.
Sidebar refreshes do not change it. A conflict leaves the draft
and a “Load saved description (replace draft)” button / its language equivalent.
Choosing the button replaces the local draft with read content; the form does not
do this automatically. A transport error also retains text and revision.

Existing window generations, concurrent-write lock, read-error retry
and waiting for an in-flight write on reopening are preserved.
Success refreshes the sidebar. The description is rendered as text,
without executing HTML. Draft/revision live in tab memory, without guaranteed
retention after close/reload. There are no realtime description-change notifications;
another client reads it on the next opening/refresh.

R02/F27.1: the description field has an accessible name from Neko's visible heading.
Before disabling an active control, the client moves focus to the Info panel.
After response it restores the control (or field/new retry after rebuilding),
only if the form remains current and the user has not moved
focus. A write error permits retry with Enter without finding the button.
Close/reopen and selecting another tab do not reclaim stale focus.

400: validation; 401: no authorized session/guest; 403: active account lacks rights
or CSRF/origin failure; 404: unknown/retired project; 409: description conflict;
503: SQLite failure without exposing an internal path. Guest write rejection
uses existing forbidden mapping for an anonymous session (401).

## Migration and evidence

Project information needs neither DDL migration nor bulk data rewriting.
Existing `projects.metadata.info_text` remains the source of truth;
`projects.json` remains preserved evidence of an earlier import.
GET does not create a database revision, and the new-write limit does not block reads
of longer historical text. Superseded GET/POST
`/editor/{folder}/api/project_info` and `TemplateManager.set_project_info`
were removed without aliases. Consumers must migrate to IDs, PATCH and revision.
Theme SDK/DOM versions are unchanged; native client and bundled plugins did not
call the removed routes. Before deployment, use the existing
[OPERATIONS](../OPERATIONS.md) procedure; this stage does not restart the private installation.

`test_project_info.py`: real local/team, guest/password rotation/revocation,
current administrator role, concurrent conflict, idempotent retry, rollback,
configuration/source preservation, no GET mutation, validation/CSRF,
retired project, OpenAPI and old routes returning 404. `test_history_info_ui.cjs`:
literal text, delayed reads/writes, errors/retry, member and description
clearing, two-form conflict and lost write acknowledgement.
R02/F23.1/F27.1: history/Info in Chromium/Firefox/WebKit, plus two
390/1280 px scenarios with real menu, Tab/Enter/Escape, failed
write, read retry, retained focus and no late-ACK focus theft.
Results: [E11_RESULTS](E11_RESULTS.md). Physical phones, other
M04–M06 work and E10/E11.1 acceptance are not closed by this stage.
