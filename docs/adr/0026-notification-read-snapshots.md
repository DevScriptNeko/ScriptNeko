# ADR 0026 — Marking notifications through a signed boundary

Status: accepted, M04x, 25.09.2026.

The old read_all write marked every account notification present at write time,
including new notifications or those hidden after access revocation. Retrying
a lost response could include more entries. Lists and counts came from separate
connections.

A Notifications read creates the list, count and signed snapshot in one
transaction. The snapshot binds the account, an increasing-ID boundary and a
hash of visible projects/role. Mark-all checks current permissions and that
boundary in one write transaction. A different scope produces 409; new IDs
do not enter the command. Read state is monotonic and convergent and needs
no receipts.

An unsigned through_id would let clients extend the boundary beyond what they
read. An ID boundary alone is also insufficient because a new grant exposes
older entries. Sending every notification ID would grow with history. A separate
receipt/snapshot table is unnecessary for this monotonic write. The scope hash
deliberately conflicts even after access to an empty project is granted.

The token uses a separate salt, HMAC-SHA256 and a size limit. It grants no access,
has no time expiry and contains no content. Current permissions still apply;
key rotation requires rereading. Clients retain unresolved intent for the tab's
lifetime and retry only after a click. Commands are not automatically restored
after reload. DB V10 and task/comment writers are unchanged.
[Contract and limitations](../development/NOTIFICATIONS.md).
