# Saving review translations — M04o

Review on the dashboard and translator page saves translations through the
same EditService as the editor, with `review` surface. The draft/command model
belongs to the host (`static/review-edit-client.js`); `advanced_features.js`
connects it to the existing popup. The theme supplies HTML/CSS without copies of storage,
API or conflict rules. Contracts at this checkpoint: DOM 1, SDK 2.0, SQLite V25.
K06d changes neither HTTP route nor database schema.

## API

`POST /api/v1/projects/{project_id}/documents/{document_id}/review-edits`

```json
{
  "operation_id": "review-example-operation-0001",
  "edits": [
    {"id": 12, "expected_revision": 7, "target_text": "New translation"},
    {"id": 13, "expected_revision": 2, "target_text": ""}
  ]
}
```

[OpenAPI](../../schemas/review-edits.openapi.json) is the machine-readable contract.
Project/document/entry IDs and revisions come from read data;
game keys and folder names do not select write targets. JSON has
strictly the fields above; query parameters, actor, source/status/lock, surface
and client IP are rejected. Empty content deliberately clears a translation.

- Active-account session and CSRF; current administrator or project member.
  Guests cannot use review, even with guest editing in the editor.
  The server derives author from session and IP from the transport peer, not X-Forwarded-For.
- 1–10000 unique entries from one document. target_text: valid Unicode,
  up to 1 million characters; revision: integer 0..2^63-2; id: integer 1..2^63-1.
  operation_id: 16–128 characters from A–Z/a–z/0–9/_/-. Missing revision yields 428.
- Every entry is checked for membership, revision, lock and plugin
  validation. Any item failure rejects everything. History/TM/outbox/receipt
  are created in one transaction, without another legacy_web write path.
- Repeating an identical body with operation_id returns the original receipt, including
  after later entry changes. ACL is rechecked before replay.
  Changed body with a used operation_id yields 409 operation_conflict.
- 200: `{success:true, operation_id, entries:[...]}`. Returned entries snapshot
  the write; they do not guarantee freshness relative to later authors. Output export
  and event delivery may await outbox; 200 acknowledges the DB transaction.
- 409 conflict contains `current`; 423 locked does too. Other errors: 400 invalid,
  401/403 access/CSRF, 404 missing target, 428 missing/invalid revision,
  503 unavailable database. SQLite details are not exposed. The client treats connection
  loss, timeout and 5xx as uncertain outcomes, not evidence of transaction rejection.

## Drafts and retry

The client stores latest drafts separately from the exact submitted command.
A document has one in-flight write. Double click does not create another
request; changing a draft during a write changes neither its body nor operation_id.
After an uncertain outcome, the next Save confirms the previous operation. If
the user kept typing, the UI reports remaining changes; the next Save
sends them with a new ID and the acknowledged write's revision. There is no hidden
automatic save after reload, document change or popup closure.

sessionStorage is scoped to installation, account and tab. A versioned
envelope validates ownership; its internal key is the
project_id/document_id pair, with entry_id on drafts. The body is persisted before
sending. Reload restores the exact command and newer drafts; a server read
replaces neither local text nor its CAS baseline. Only a valid receipt,
verified conflict/current or locked/current releases the command.
Access rejection after a lost ACK retains it, as does operation_conflict;
the client does not silently assign a new ID. [Full rules](EDITS.md).

An acknowledged write updates state even after the user moves to another
document. It does not change their current form. A server snapshot never
rolls back a known revision; a late own receipt does not replace a newer read.
A draft typed after dispatch stays marked modified. A conflict
allows preparing local text for a write on the current revision, loading
the server version or returning to editing. Resolution concerns one entry;
other batch drafts remain. The decision alone does not write.

When storage/quota is unavailable, the UI warns against closing the tab before
write acknowledgement. The attempt/drafts then exist only in process memory;
we do not claim unsaved-draft recovery after close/reload.
Quota failure while clearing an already-persisted command retains the previous journal
for exact retry. Historical `scriptneko-review-drafts:{user}` records are neither
read normally nor deleted. Explicit recovery copies
only selected text into a specified field, preserving the original and requiring
a new save decision. It does not transfer old IDs, revisions or commands.
[Storage scopes and recovery](BROWSER_DRAFTS.md).

## Migration and development

`/review/save` and `LegacyWeb.review_save_data` were removed without aliases. Clients
should refresh after updating. New extensions call documented
services/SDK/API, not private tables or legacy handlers.
Since M04af, `/review/get_data` is removed. Explicit preparation POST retains
adoption of new source/output units; a separate page GET reads canonical
entries by ID. Existing text/drafts stay protected.
[Preparation, reads and limits](REVIEW_DOCUMENTS.md).

Public DOM names `openReviewEditor`, `saveReviewChanges`, `markModified`,
`revertTranslation`, `closeReviewModal` remain. Host runtime index_1 and
translator_1 load review-edit-client before advanced_features. Save status
has role=status and is created above the table, without compressing header actions or requiring
a new control copied into themes. No package or bundler was added.

R02/F12.2: Neko shares both pages' popup markup through review-modal.html.
At narrow widths, editing fields occupy a full row, Save has
its own row and long full filenames can be scrolled by touch/keyboard.
At narrow/short viewports, table/discussion use one
main scrollbar, with actions visible in a sticky header. Textarea's accessible name
contains its label and entry key; Close has a translated name.
IDs/handlers, write API, drafts and conflicts are unchanged.

## Verification

R02/F21.1: the conflict window has an accessible name and initial focus on “Back to
editing”. Escape closes only the conflict, preserving preview/draft. After returning
or selecting a version, focus enters the correct row of the still-open document.
The global Escape handler respects an active native dialog and a canceled event.
`test_edit_conflicts_ui.cjs` checks keyboard at 390/1280 px; related
`test_review_mobile_ui.cjs` still checks normal closure of the entire preview.

- `test_review_edits_http.py`: real isolated local/team, atomic batch,
  CAS, lock, ACL including replay, guest denial, unrelated IDs, strict JSON, CSRF,
  receipt rollback, plugin veto, literal Unicode/empty target, OpenAPI and 404.
- `test_review_edit_client.cjs`: exact retry after reload, single flight,
  newer typing, late receipt/newer server, resolution, quota, migration.
- `test_review_edits_ui.cjs`: both mobile surfaces, real API, lost ACK/reload,
  late response after navigation, second-document drafts, quota and conflict.
- `test_review_mobile_ui.cjs`: both entry points, actual long Unicode name,
  light/dark, 320×844, 390×360, 844×390 and 1280×900; geometry without overlapping
  buttons, no horizontal overflow, field access with sticky header,
  keyboard filename scrolling, save and independent comment draft, Escape/focus
  return, reopening and restoring source. Chromium/Firefox/WebKit;
  low viewport height does not replace a physical iOS/Android keyboard.
- Dependencies: test_edits_http, test_access_policy, test_frontend_http,
  test_edit_conflicts_ui, test_review_discussion_ui. Full results and
  unfinished environmental acceptance are in the [ledger](../implementation/PROGRESS.md).
