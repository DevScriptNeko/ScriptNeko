# Assigning recipes to a project — K02a

As of 01.10.2026. A project stores only `templates: list[str]`.
These are parser-recipe names, independent of the application's appearance theme.
There is no parallel `template` field or handling in current services,
repository, public projection or parser selector.

## Current contract

Names are nonempty, without surrounding whitespace or duplicates.
Validation rejects a scalar, `null`, items of other types and the old field even
when a request also contains valid `templates`.
Creating a project without a list stores explicit `[]`. Saving configuration
and finalizing a draft require at least one existing recipe.

Order breaks ties between matching recipes. Per-file recipe selection,
content recognition and rejection of unmatched JSON are preserved.
The settings form and shared wizard list preserve selected-item order
even when the recipe catalog is sorted differently.
Saving other project settings must not change parser priority.

Sources: [validation](../../src/scriptneko/services/projects.py),
[repository](../../src/scriptneko/adapters/persistence/projects.py),
[selector](../../src/scriptneko/adapters/project_recipes.py),
[Projects OpenAPI](../../schemas/projects.openapi.json),
[Configuration OpenAPI](../../schemas/project-configuration.openapi.json).
Both OpenAPI documents are version 2.0.0; HTTP paths remain in API v1.

## One-time SQLite V21 migration

The [migration](../../src/scriptneko/adapters/persistence/project_recipe_assignments.py)
runs before services start, in the migrator's shared transaction:

- The presence of `templates` takes precedence over `template`, including `[]`
  and historical `null`. This preserves the old selector's rule.
- Historical text becomes a one-element list. Both fields absent, or `null`,
  becomes `[]`.
- Only during migration, surrounding whitespace is trimmed, duplicates,
  empty names and the old `TBD` marker are removed. A name's first occurrence
  retains its position. Runtime does not perform this conversion.
- Invalid types stop the entire migration with the project identifier.
  Neither numbers/objects are converted to names through `str()` nor earlier
  records partially committed.
- Only `template` is removed. Other metadata, IDs, accounts,
  permissions, dialogue and history remain. Projects with `metadata=NULL`
  remain retired. Valid records are not rewritten, so
  migration does not increment their project-change counter.
- `projects.json` remains unchanged adoption evidence. The V21 ledger
  prevents repeat conversion and running an older version against the new database.

Before deployment, a consistent installation backup is required as described in
[OPERATIONS](../OPERATIONS.md). Tests used synthetic data;
the migration was not run on the user's private installation (R04).

## Revisions and in-flight operations

We do not rewrite approved plans, job snapshots or receipts.
An unapplied import plan with the old scalar in its context does not match
the current list: HTTP 409 requires a new preview. A plan with an unchanged,
canonical list still matches. A completed import's acknowledgement can
be reread after current permission checks; changing
representation does not rerun import.

## Acceptance and further scope

Tests cover order, field conflicts, empty lists, whole-transaction rollback,
history, restart, old-field rejection, local/team configuration,
ZIP finalization, parser selection, import/export and file catalog.
Chromium checks order after saving and reopening settings.
Evidence: [PROGRESS](../implementation/PROGRESS.md).

K02b completed: [one recipe store and separate-sample migration](RECIPE_STORAGE_MIGRATION.md).
K02c covers XML aliases, CSV semantics and recipe-definition versioning.
An old wizard draft in localStorage (`d.templates || d.template`) is
a separate persisted client document; its migration/recovery together
with account/project identity belongs to K06. K02a does not claim completion
of that browser migration or all of K02.
