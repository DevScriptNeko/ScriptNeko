# The Letter — bounded SQLite text (experimental)

The separate `protected-ui` variant qualifies all 1,420 English UI/journal
values in the current Steam profile. It preserves exact ordered bold tags,
line breaks and email packets while allowing their surrounding text to change.
Other schemas, columns and legacy plain-text variants retain their old guards.
All current English fields passed native SDK edits and fresh reads; schema,
row IDs, keys and other language columns remain unchanged. Game rendering and
fonts are not executed or qualified by these file tests.



Own implementation for exact observed simple `localized_texts` SQLite schemas. It stages bounded user-provided database bytes in a private temporary file, opens that copy read-only, copies it into memory before editing, refuses all additional schema objects including triggers and views, disables extension loading, validates integrity, uses fixed SQL and bound parameters, and compares every row and field before and after edits. No original game file or path is passed to SQLite. Temporary cleanup after crashes, Windows ACLs, private-directory integrity and storage quotas require host-level review. Only self-contained rollback-journal files with the observed 4096-byte pages and exact declared file length are accepted; WAL inputs are refused. Unknown columns, schema, data types and unsafe text controls are refused or omitted. Empty/no-change export returns original bytes.



[SQLite's file format](https://sqlite.org/fileformat.html), [SQLite backup API](https://sqlite.org/c3ref/backup_finish.html), [read-only immutable URI options](https://sqlite.org/uri.html), and the [deserialize API safety guidance](https://sqlite.org/c3ref/deserialize.html), and [SQLite license](https://sqlite.org/license.html) are primary public references. SQLite is public domain according to its official license page; it is a separate standard-library dependency, not game code. The plugin itself is GPL-3.0-only. This implementation avoids Python `deserialize` for untrusted input because that API exposes no explicit extra input-buffer padding recommended by SQLite. User-facing behavior of the game's loader is not verified. No game assets, story, keys or code are distributed; this is not a legal guarantee. GPL-3.0-only.



Each parse may temporarily stage up to 16 MiB and requires 32 MiB additional free space; these checks do not reserve a global quota. Normal cleanup is automatic, but abrupt termination can leave a private temporary copy. Windows DACL and same-account interference are not independently guaranteed. The post-backup byte comparison detects a substituted snapshot after SQLite reads it; it is not a sandbox or protection against defects in the native SQLite library.



Only the supplied database bytes are inspected; external journal or WAL sidecars are neither read nor incorporated. Use a closed, consistent database snapshot without a hot journal; the header alone cannot prove a sidecar is absent.


Cancellation was tested by injecting a cancellation object directly into the codec. The current host format registry does not pass the job cancellation object into an individual format call, so interrupting a long parse or render from the UI is not verified.

Version 1.0.1 adds a bounded native-replacement comparison for the asset host. It validates both databases and compares their full logical content, including schema metadata, rowids, tokens and all columns, including values excluded from editing. Legitimate edits in different SQLite write orders may produce different physical pages; after this comparison the host publishes its own canonical render from the original. This is a logical-content check, not a claim that every unused SQLite page byte is equivalent. The comparison can hold two bounded databases and their scanned rows at once. A host without this check must not treat matching visible units as proof that other database contents are unchanged.
