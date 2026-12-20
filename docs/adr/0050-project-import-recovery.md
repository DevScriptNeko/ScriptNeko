# ADR 0050 — Resuming project publication from ZIP

Status: accepted, 01.10.2026, R02/F02.1.

## Problem

Abrupt process termination after the directory rename but before the SQLite commit left
an unregistered project. Retry always returned 409. Deleting files after every
exception is also unsafe: the commit may have succeeded and the DB lock may
already be released. SQLite and the filesystem do not share a transaction.

## Decision

The adapter owns a versioned publication intent outside the project directory,
in `import-recovery`. It writes the intent atomically before rename, under the project
write lock. It binds the folder, actor, upload_id, name and ZIP hash to the
directory identity on the local filesystem. It changes neither the public API nor the DB schema.

When the same archive is uploaded again, the current administrator is
authorized again. Before adopting an unregistered directory, its
identity and complete file/directory inventory are checked against the newly extracted
ZIP. Published data is neither overwritten, merged nor deleted.
A previous commit is recognized by the SQLite receipt; it takes precedence over
the journal and preserves later file edits.

We add neither a new service scanning all directories at startup nor a second
project writer. Recovery is part of the existing ProjectImports.upload,
triggered by an explicit retry. The previous deletion-on-exception behavior is removed.

## Consequences

An ordinary commit error can also leave a directory with an intent to resume.
A changed request, files, identity or damaged journal requires review;
automation does not guess ownership. Historical directories without an intent are not
recovered automatically. Retry hashing holds the DB lock and may
delay other writers; this is a limitation of a single local installation.

A copied directory has a new identity; transferring it requires the evidence described
below. We do not refresh it based on its name alone. Committed projects
use the receipt without this verification. Staging remnants after process interruption
are not deleted automatically. Fsync of the intent file does not guarantee
survival of a power failure or support for network filesystems.

Evidence: a child process terminated with os._exit before/after rename and after commit,
HTTP local/team, changed/replaced files, concurrent retry and uncertain commit.
[Contract and limitations](../development/PROJECT_IMPORTS.md).

## Addendum 01.10.2026 — F02.2: Controlled copy

Migration under an exclusive source lock checks the original identifier,
journal consistency and the copied project's full inventory. It updates
directory_id only in the copy's unpublished staging area. The migration receipt
contains hashes of the already-updated files; the source remains unchanged.

Backups receive format 2 and an explicit import_publications inventory from this verification.
Restore accepts these entries only after checking the manifest, all
archive hashes, and restored project files and directories. It writes a new
identifier in the copy before publication. A write/inventory error aborts
the entire operation. The import journal remains version 1; SQLite/API/SDK are unchanged.

The reader retains format 1 backup support as a durable-data boundary,
without permission to transfer pending-import ownership automatically.
Manual copies, invalid/unknown journals and replaced directories also do not
receive this permission. A backup is trusted administrator input;
hashes check integrity, not signatures or authorization.
Reupload still passes the current ACL and comparison with the original ZIP.
