# ADR 0036: Separate preview service and shared sample decoder

## Current reading — 2026-10-27

The read-only preview and shared strict decoder remain. The final paragraph's
four remaining catalog/write routes describes this batch's checkpoint; their
later replacement is recorded in [ADR 0037](0037-conditional-recipe-storage.md).
Current preview and recipe storage are separate services.

Status: accepted, 26.09.2026 (M04ah.1).

## Decision

Recipe authoring has two distinct boundaries: pure parsing and durable definition
writes. RecipePreviews owns the first, checking current administrator authority
before and after expensive work. Catalog/writes have the separate M04ah.2
migration, covering concurrent-write conflicts and atomic publication.

Samples from the user's computer and project disk are decoded by one function
based on formats.Text. Uploading a local file does not persist it. This supports
the same encodings, including UTF-32 BOM and Windows-932, and the same errors
in every supported browser. It replaces implicit, potentially lossy FileReader
decoding. Processing happens on the application server; it is not an offline
feature running entirely inside the browser.

Preview directly uses existing FormatRegistry and validate_recipe without the
GenericFileTemplate file adapter or a saved recipe. Detached JSON/XML/CSV tree
data is produced by formats.preview using the importer's selection. No fictitious
common tree format is introduced for plugins; their primary contract remains
Format API 1 units.

## Consequences

Preview has no durable effects or idempotency key and may be repeated. Sample
bytes, recipe metadata and results are bounded, but trusted parser code still
runs in the host process without CPU isolation. Unexpected exceptions are not
public diagnostics. FormatError messages are deliberately a public parser-author
contract and must contain no secrets.

The only route removed in this batch is /templates/preview. The four catalog/
write routes explicitly remain for the next batch, without adding aliases.

[Contract](../development/RECIPE_PREVIEWS.md),
[previous source boundary](0035-recipe-source-boundary.md).
