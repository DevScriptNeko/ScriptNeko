# Canonical recipe definitions — K02c

As of 01.10.2026. The sole current contract requires `schema_version: 2`.
It applies to the wizard, API writes/previews, plugin examples,
store and translator. HTTP remains under `/api/v1/`, Format API is
version 1 and the plugin SDK is 2. These independently version different contracts.

## Author fields

- XML requires nonempty `base_unit_xpath`, `id_source`, `source_path`.
  `id_attribute` and `source_tag_path` are rejected even when new fields are also supplied.
- CSV requires `gender_column`: a nonnegative zero-based index or `null`,
  which disables gender reading. An absent field is an error, not selection of column 1.
- Options for custom plugin formats remain theirs. XML/CSV conversion
  covers only these two built-in formats, not similarly named plugin fields.
- Definitions imported through the API must already use the current schema. Runtime
  does not convert old inputs. JSON Schema, both OpenAPI documents and examples agree.

## Installation migration

Back up code and all data following [OPERATIONS](../OPERATIONS.md).
At startup, under the installation lock, the [catalog migrator](RECIPE_STORAGE_MIGRATION.md)
moves flat files and V1/V2 envelopes into storage **V3**, and their definitions to 2.
The catalog marker is `.recipe-store-version` containing `3\n`.

Only the migrator interprets an absent version as historical 1. For XML,
it preserves the earlier precedence of a nonempty canonical field, then
its alias, and removes the alias. CSV without `gender_column` receives `1`;
stored `null` is unchanged. Unrelated metadata, samples, storage revisions,
acknowledgements and creation identifiers are preserved. Unknown versions or invalid
definitions stop startup. A definition labeled 2 is not silently repaired.

SQLite **V22** applies the same conversion to `translation_jobs.snapshot.recipe`.
Other job settings, states, batches, attempts and received responses are
preserved. Migration neither resumes jobs nor calls providers. Compacted
snapshots without recipes need no conversion. A failure in any snapshot rolls back
the entire transaction and version entry; after correcting its cause, startup can be retried.

File migration is resumable and database migration transactional; they do not form
one shared transaction. If the catalog has migrated but the database has not,
services do not start. The next attempt completes the database. Do not run older
code against partially or fully migrated data; restore the entire backup.

## Imports and exports after updating

The definition hash changes. We do not rewrite acknowledgements, approved
plans or evidence of earlier exports. Repeating a completed import
returns its stored result. An unexecuted old plan requires another preview.

A file with an earlier import acknowledgement requires another preview and
approval before export. This includes files without text changes:
preview then returns a plan with an empty change list; applying it updates
the recipe binding. Text does not need changing or retranslating.
The user still chooses which actual differences to import; choosing `keep`
preserves local translations. Entries, IDs and history remain untouched.

Acceptance covers XML/CSV parsers, conflicting aliases, explicit null, interrupted
V2→V3 catalog writes, V22 rollback and an actual restart with queue, import
acknowledgement and export. Evidence is in the [ledger](../implementation/PROGRESS.md).
Tests use synthetic data; the private installation was not migrated.
