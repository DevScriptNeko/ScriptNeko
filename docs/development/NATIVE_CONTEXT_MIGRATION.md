# Native language context: explicit offline migration

This native-context contract was introduced with SDK 2.16. The current host
SDK is 2.21.0; PackageCodec API 2, native workspace schema 2 and portable project
format 4 remain the relevant persisted contracts. It has one reader for each current schema.
ArchiveCodec, ImageCodec and Format API stay at 1. Unit has the same six fields.

Native imports freeze an explicit canonical source/target pair. The same pair
must appear in the original intent, workspace and project. Never infer original
intent from current settings, OS language, folder names or existing translations.

## A stopped installation with workspace 1

Make a normal installation backup and stop its server and native clients. Use
the new release's Python environment and explicitly select its data directory:

```powershell
./.venv/Scripts/python.exe tools/native_context_migration.py --data-dir "C:/path/to/data" plan --project-id PROJECT_ID
./.venv/Scripts/python.exe tools/native_context_migration.py --data-dir "C:/path/to/data" migrate --project-id PROJECT_ID --operation-id NEW_32_HEX_ID
./.venv/Scripts/python.exe tools/native_context_migration.py --data-dir "C:/path/to/data" recover --operation-id SAME_32_HEX_ID
```

The tool takes the installation lease. It starts no application, translation
queue, provider worker or game executable. Trusted native codecs from the
selected release perform bounded reinspection; their dependencies must already
be installed. Profiles and format versions remain pinned.

The original completed import must prove its canonical language pair, project
ownership, full selected source declarations, byte fingerprints, profile and
document/graphic publication. The project pair must still match. A missing
intent, changed source, different parsed units, changed frame or inconsistent
database source evidence causes refusal and requires a new native import.

Migration builds a new workspace under a new import ID. It compares source,
member, document and frame evidence and the full parsed units with retained
baselines. It stages and publishes the new directory before changing the
project's native import binding in one SQLite transaction. A durable journal
allows explicit recovery after a directory publication or uncertain commit.
Recovery validates ownership and source relationships as well as byte hashes.
The original job, workspace, receipts, completed exports and ZIP files are kept
unchanged. Existing editor translations and graphics keep their identities.

Use the same operation ID for a retry. Do not delete or edit a retained journal
to bypass a refusal. No migration runs automatically at application startup.

## Project ZIPs from format 3

The format-4 importer rejects earlier outer formats. Ordinary, non-native
format-3 projects can be converted explicitly into a separate new file:

```powershell
./.venv/Scripts/python.exe tools/convert_project_package_v3.py old_scriptneko.zip --output converted_scriptneko.zip
```

This bounded converter changes only the outer manifest version, preserves every
other member byte and validates the entire result with the current reader before
exclusive publication. The source ZIP and any existing destination are never
overwritten. It opens no application or database.

A native format-3 ZIP omitted the original import intent. Current project
metadata alone cannot reconstruct that proof, so this converter explicitly
refuses native payloads. Migrate the original stopped installation and export a
new format-4 ZIP, or perform a new native import from the original game files.
There is no silent choice of EN/PL and no archive patched in place.
