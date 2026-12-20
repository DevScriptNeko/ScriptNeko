# ADR 0018: File lists without holding a transaction during disk scans

Accepted 25.09.2026, M04e.

The old list handler made five independent database reads and a filesystem
scan. Status data, counters and assignments could describe different moments,
while access and mapping logic was coupled to Flask.

FileCatalog checks current access, scans sources outside SQLite, then rechecks
access/recipe assignments and reads all metadata in one transaction. Assignment
changes during the scan produce a conflict; revoked access blocks the response.
No atomic disk/database snapshot is promised.

Extract the existing editor scanner into ProjectSources and share it with sync.
Do not replace it with DashboardFiles, whose directory policy, parsing and
progress have different meanings. Scan errors are not empty lists. GET neither
imports nor writes.

Lookup uses project and entry IDs and returns the canonical document/key even
after the source has been removed from disk. Old routes and only the superseded
facades are removed after caller migration. No new database version or SDK
rights are introduced.

The trade-offs are a full uncached scan, no filesystem transaction and no recipe
version tracking during reads. After disk/recipe changes, the client refreshes
the list. These boundaries are explicit in
[FILE_CATALOG](../development/FILE_CATALOG.md).
