# ADR 0012 — Recipe-file identity and sample writes

Status: accepted, 22.09.2026. Scope: E11.1/F05, local/team application.

Update: ADR 0037 superseded write/delete rules with CAS and tombstones, while
[the K02b startup migration to V2](../development/RECIPE_STORAGE_MIGRATION.md)
superseded historical-file reads. The following records the original decision,
not the current storage format.

## Problem

`secure_filename(name)` is lossy, so different names can produce the same file.
Reads and deletes calculated that same path and could not handle recipes saved
manually under another filename. On duplicate names, the registry selected the
last file. Separate JSON and sample writes could leave an inconsistent pair.

## Decision

The JSON name remains the public identity used by projects. The `RecipeStore`
adapter finds exactly one file with that name. A new file gets a random
`recipe-<uuid>.json` identifier; an existing file retains its path. Missing
definitions return 404, duplicates 409. The registry excludes repeated names;
the operator resolves duplicates with the server stopped. Requests do not supply
file paths, and symlinks or directory escapes are rejected.

New writes include the sample as `sample_content` in the same JSON, so
`fsync`/`os.replace` commit both parts together. An old `.sample` file with the
same basename is a fallback only if the JSON field is absent. After a successful
write, the sample moves into JSON. No bulk startup migration is performed.

The adapter serializes its operations with an application-local lock. The
installation's OS lock excludes another server; manual file modifications
require stopping the server. This is neither a distributed lock nor a revision
mechanism for administrative edits.

## Compatibility and consequences

HTTP routes and the `name` field remain. Legacy POST/save without `create_only`
upserts by exact name. The new wizard creates with `create_only=true`; attempting
to overwrite an existing name returns 409. Editing the same name updates the
file. Renaming in the wizard creates a copy, retaining the old entry and
assignments. Deleting does not automatically rewrite project assignments.

Format API 1 and SQLite V5 are unchanged. Old administrative versions that
calculate slugs cannot handle the new filenames correctly; downgrade restores
code and data from the same backup. Retained old sidecars may enlarge backups
but never overwrite a newer JSON sample. Deletion removes JSON and its sidecar;
no atomic multifile-deletion transaction is claimed.

The plugin-format GUI edits config as a JSON object and displays the sample as
text. Format and additional metadata are preserved; the host runs the parser
when saving. The built-in JSON parser is not selected solely by file extension.

## Evidence

`tests/test_recipe_store.py`: ASCII/Unicode/case collisions, manual filenames,
legacy samples, duplicates, write failure, sample validation, ACLs and concurrency.
`tests/test_admin_workflows_ui.cjs`: full Workbench recipe editing, invalid
config, collision denial and preservation of sample/type/metadata after reread.
