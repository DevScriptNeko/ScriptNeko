# K07d — canonical collaboration and asset relationships

2026-10-03, SQLite V29. [Decision](../adr/0052-collaboration-target-identity.md).
Accepted on synthetic local/team data. No private migration or 20133 restart.

## Model and migration

- Tasks have a project FK, nullable document/entry FKs and immutable private
  context_snapshot. IDs, titles, content, revisions, dates, replies/read-state and
  receipts are preserved. Missing historical targets detach live references
  without creating documents or looking up unit_id.
- Task notifications reference only task FK; reads derive current document/entry
  from the task. Entry notifications have their own document/entry FKs. Kind
  does not change on deletion; unavailable targets expose false/NULL public
  IDs, labels, URLs. Snapshot retains original history.
- Chat groups/outbox have project FKs; DMs remain account-scoped. V29 changes only
  project_folder→project_id in persisted chat_operations group projections;
  other values/fingerprint stay unchanged.
- Images have matching document/entry FKs. Journal/cleanup has project FK and
  immutable storage_folder for I/O. Pending work needs a live target; completed/
  expired receipts retain deleted targets. Authorization precedes receipt;
  receipt lookup precedes requiring the current entry.
- Realtime accepts project_id and includes it in project payloads. Clients filter
  tasks/groups/dialogues/attachments by ID, without treating DMs as project
  groups. Revocation affects active sockets/pending outbox.
- GuestEntry and every HTTP/socket consumer use fresh
  guest_project_grant_v1:<project_id>. Old folder cookies grant no access.
  Renaming a folder retains the grant; password change invalidates it.
- Task CREATE has only command_version 2/IDs and never adopts old fingerprints.
  UPDATE/reply/DELETE retain receipt meaning. Explicit old-CREATE incompatibility
  does not create a new task.

V1–V28 stay frozen. V29 checks known DDL/inbound dependencies, copies/maps tables
inside the migration runner's isolated transaction, preserves high-water marks
and verifies hashes even for unchanged data. Full preflight supports V25–V29.
Reports reveal no content/folders and open no data paths. Unknown/conflicting
relations block migration without modifying source data.

## Evidence and scoped tests

Windows 11, Python 3.14.3, Node 24.19, repository .venv/Playwright Chromium.
Every test application has private synthetic directories.

| Scope | Result | Private .artifacts log |
|---|---|---|
| Tasks/lists/replies/notifications local/team |66 PASS,116.459 s|k07d-task-notification-final.log|
| Chat/guest/presence/attachments local/team |116 PASS,181.016 s|k07d-realtime-attachments-final.log|
| V29, collaboration/security/guest HTTP |54/56 initially;2 old fixture payloads corrected and passed below|k07d-integrated-collaboration.log|
| Historical V25/V26 preflight, receipts/deleted entry/guest restriction |50 PASS,16.050 s|k07d-historical-and-receipts.log|
| Frozen V28/nonempty old-fixture reconstruction |31 PASS,9.538 s|k07d-frozen-v28.log|
| Other project's folder equals an ID, scope/detach collision |21/23 before 2 fixture assertion fixes; both guest cases passed in 116 above|k07d-v29-and-scope.log|
| Presence current/foreign/disconnected scopes |6 PASS|node --test tests/test_presence_client.cjs|
| Tasks/notifications/chat/guest/images, mobile/light/dark UI |60/62 initially;2 old mocks/URL assertions corrected, both PASS18.2 s|k07d-ui.log, k07d-ui-repair.log|
| Architecture/HTTP/Ruff/diff |319 modules0 violations;142 rules164 operations151v1,0 exceptions/errors; Ruff/diff PASS|k07d-architecture.log, k07d-http-surface.log, k07d-ruff.log|

Nine V29 cases cover values/sequences, read-only preflight, conflicting targets/
unknown dependents, deletion/cleanup, immutable snapshots/paths/final receipts,
closed JSON types, independent backups, precommit exceptions and actual process
death during rebuild with rollback/retry. Tests:
tests/test_collaboration_identity_migration.py.

The two UI failures were not hidden by weakening contracts: chat fixture payload
received project_id/negative foreign-project coverage; URL assertions use the
server's public editor_url with quoted folder. An actual DELETE test exposed
and removed conflicting duplicate notification references.

Local\ScriptNekoParallelUI covered startup/tests/cleanup; no 20135/20136 listeners
remained. uv was absent from session PATH, so isolated k07d-ui.config.cjs used
the existing .venv interpreter. No global tool installation/configuration changes.

This is targeted K07d acceptance, not full host regression. At this milestone
H04 followed K07f; physical devices, native visual assessment and licensing were
separate gates. Next K07e covered jobs/latest/scope, source preparation, catalog/
context, queue manifests, hook/dashboard invalidation and project preferences.
