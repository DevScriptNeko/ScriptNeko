# ADR 0016 — Conditional project-information writes

Status: accepted, 24.09.2026. Scope: M04c, local/team.

Project information was written through older HTTP and TemplateManager paths
without detecting concurrent description edits. Its store is already part of
project metadata shared with translator configuration.

ProjectInfo owns reads and conditional writes through `/api/v1/projects/{id}/info`.
ProjectsRepository and EditsRepository authorization operate in one UOW. PATCH
changes only info_text, preserving fresh values of other metadata. The revision
identifies the description value and project, so configuration changes do not
invalidate the description form. Conflicts retain the draft for the user to
resolve.

Setting a value already saved succeeds after current authorization. This is
sufficient for safe retries without side effects; no receipt, outbox or DDL
migration is added. The revision validates a value (A→B→A restores A), rather
than providing monotonic history. Durable drafts or realtime project information
are not promised.

Member/guest reads, administrator-only writes and existing data are preserved.
The UI and tests migrate to the new contract. Superseded routes and facade are
removed without aliases. SQLite/SDK/DOM versions are unchanged.
[Contract, limitations and example](../development/PROJECT_INFO.md).
