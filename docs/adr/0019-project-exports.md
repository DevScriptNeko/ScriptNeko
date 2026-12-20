# ADR 0019: One export contract, two content variants

Accepted 25.09.2026, M04f.

Editor and dashboard downloads had separate handlers that built ZIPs in RAM
and depended on global db_mysql. Move actual callers to ProjectExports with
project ID, explicit actor and an ExportArchive adapter. Remove old entry points
after migration rather than maintain aliases.

edited retains every canonical file. output retains existing output files,
replacing imported ones with canonical revisions and preserving raw companion
files. These behaviors are not combined into an ambiguous list. Both use the
existing EditExporter and its saved provenance.

Building does not hold a service transaction. Permissions and recipe assignments
are rechecked afterwards. ZIP output spills to a temporary file above the RAM
threshold and has explicit input limits. Failure closes the spool and returns
JSON to the client, never a partial archive.

The trade-offs are a synchronous request, no consistent snapshot across all
documents, no renderer cancellation on disconnection and a browser-side Blob.
These limits are explicit; an asynchronous export queue requires a separate
task. Details, access policy and limits:
[PROJECT_EXPORTS](../development/PROJECT_EXPORTS.md).
