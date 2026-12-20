# ADR 0035: Raw recipe samples outside the dialogue catalog

Status: accepted, 26.09.2026 (M04ag).

## Context

The wizard needs a file before a recipe exists, including immediately after
importing a ZIP draft. FileCatalog/ProjectSources selects files using assigned
recipes and skips output directories. Dialogue import also has durable effects.
Neither flow is suitable for raw recipe-authoring samples. The old read handler
guessed encoding and could drop characters.

## Decision

RecipeSources owns project-ID-based sample access without requiring a complete
recipe. SampleStorage isolates disk access, scan/read limits and path checks.
The service shares ProjectsService's current membership policy and rechecks it
after I/O. It creates no documents, entries, history or events, and no second
project-identity model or durable sample table.

One bounded byte snapshot supplies strict Text.decode and SHA-256. BOM is
authoritative; users explicitly choose other encodings. Valid JSON/XML/CSV is
not a criterion for guessing encoding. Sample interpretation remains with the
wizard and the importer's same FormatRegistry.

Names occupied on disk are separate, bounded administrative information. They
replace neither the ACL-filtered project list nor authoritative collision checks
during create/import. Create does not adopt an existing directory. A dialogue-
editing guest grant alone does not permit browsing private files.

## Consequences

Drafts without recipes work without running importers. The dialogue catalog
retains its own semantics. A public sample key remains a relative game-file
path; file changes between operations do not require identity migration. No
atomic snapshot is guaranteed against an untrusted local process modifying
the host directory. The current wizard determines supported sample extensions
because FormatRegistry declares no extensions and not every parser is textual.
Local FileReader samples still need unification; the new selector explicitly
describes server-file encoding.

[API, migration and limitations](../development/RECIPE_SOURCES.md).

M04ah.1 addendum: local samples now use the shared decoder —
[ADR 0036](0036-read-only-recipe-authoring.md).
