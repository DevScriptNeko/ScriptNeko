# One recipe store — K02b/K02c

As of 01.10.2026. The sole current file format in `game_templates/` is
`{"storage_version":3,"record":{...}}`. Samples belong to `record.recipe.sample_content`.
A record contains required `name`, `revision`, `deleted`, `recipe`, `receipt`
and `creations`. Its filename is independent of the recipe's logical name.
The directory also contains `.recipe-store-version` with `3\n`.
This is a file-store version, independent of SQLite V22 and Format API 1.

[RecipeStore](../../src/scriptneko/adapters/recipe_store.py) reads only
this format. It supports neither flat JSON, V1/V2 envelopes, missing fields nor samples
from separate files. There is no longer a `DataPaths.samples` path in the current
installation model. [Encoding and validation](../../src/scriptneko/adapters/recipe_storage.py)
are shared by migration and writes; they reject duplicate JSON keys, NaN,
invalid versions, revisions, acknowledgements and operation-ID history.

## Startup migration

The application factory calls the [migrator](../../src/scriptneko/bootstrap/recipe_migration.py)
after acquiring the installation lock, before opening the database
or exposing services. Before deployment, make a consistent backup following
[OPERATIONS](../OPERATIONS.md). Migration was not run on the user's private
installation; acceptance so far uses synthetic data only.

With no marker or the previous version 2 marker, the migrator:

1. Reads and checks the whole directory: duplicate names, data validity, limits
   on file count/size, safe paths and converted-output size.
   Validation failure publishes no records.
2. For a flat recipe, selects `samples/<nazwa-pliku>.sample` only
   if `sample_content` is absent. Explicit `null`, empty text and an embedded
   JSON sample take precedence. A file sample must be UTF-8.
3. Preserves the recipe including unrelated author fields. A flat file's revision
   is calculated exactly as in the old read, including its sample.
   It runs neither plugin parsers nor translation. It converts XML/CSV and definition version following [K02c](RECIPE_DEFINITION_MIGRATION.md).
4. For V1/V2, preserves revision, receipt, tombstone and create-ID history.
   Historical missing `creations` becomes explicit `[]`. An adopted flat
   file receives `receipt:null` and `creations:[]`; it does not pretend to be a user operation.
5. Publishes records through fsync and atomic file replacement, preserving
   filenames. It first publishes files whose conversion reduces space,
   so a partially converted directory remains within the reread limit.
6. Finally writes the version marker atomically. Only then can runtime be created.

This is a resumable migration, not a multi-file transaction. I/O failure or process
death after the first publication can leave some files in V3, but without
the current marker the application does not expose a partial catalog. The next start checks
everything and completes remaining files. Completed records retain revision and receipt.
After the V3 marker is written, later starts do not convert data. Do not remove the marker
to import another recipe; use the public API.

`.sample` files, including orphans, remain unchanged historical
material. Runtime neither uses them nor merges them into recipes again.
Recipe deletion leaves a tombstone; it does not remove historical copies or backups.
New-write temporary files use `.tmp`, so remnants after
process death are not treated as recipes. Normal error handling
cleans them; remnants after abrupt termination can be removed offline after backup.

## Authors, retries and recovery

Author-exported JSON remains a portable recipe definition.
Import through [Recipes/v1](RECIPES.md), which assigns a revision and writes
the current format. [Plugin-author example](AUTHOR_WALKTHROUGH.md).
A flat file copied manually into an already-migrated directory is an error,
not an alternative format or silent import.

Recipe revisions and operation acknowledgements are preserved. K02c changes the definition
version and recipe copies in jobs; it does not rewrite import acknowledgements.
Preview-again/export rules are described in [definition migration](RECIPE_DEFINITION_MIGRATION.md).
Retrying a write/delete still requires the same command and current
permissions. Create-ID history still prevents delayed recipe recreation.

A damaged catalog or unknown version requires offline repair with a backup.
After failed preflight, correct the source and retry startup; after publication failure,
remove the I/O cause and retry startup. Downgrade requires restoring a compatible
code/full-data-directory pair. We guarantee neither transactions across multiple
stores nor resilience against power failure or concurrent manual file writes.

Tests: `test_recipe_migration`, `test_recipe_store`, `test_recipes`,
`test_bootstrap`, `test_new_author` and Chromium create/conflict/
lost-response retry scenarios. [Evidence](../implementation/PROGRESS.md).
K02c: [one XML field set, explicit CSV semantics and definition 2](RECIPE_DEFINITION_MIGRATION.md).
