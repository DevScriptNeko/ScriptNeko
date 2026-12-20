# Character portraits and speaker mappings

Since migration V36, an image belongs to a durable character ID, not a speaker name.
[ADR 0054](../adr/0054-canonical-characters-and-reviewed-enrichment.md) supersedes
the file-publication model historically described in ADR 0027. Current data has
one owner: context and images in SQLite. There is no file fallback or
alias for the former `/speakers/{speaker_id}/avatar` endpoint.

## Current API

- `GET /api/v1/projects/{project_id}/speakers`: exact dialogue names,
  SHA-256 of the UTF-8 name as source-speaker ID, `character_id` or null,
  `has_avatar` and `portrait`. An empty narrator speaker is allowed. Reads
  neither create characters/images nor infer mappings from aliases.
- `GET /api/v1/projects/{project_id}/characters`: all canonical characters
  from configuration, including those without dialogue, with portrait metadata and list revision.
- `GET /api/v1/projects/{project_id}/characters/{character_id}/portrait`:
  `success`, `project_id`, `character_id`, `revision`, `portrait`.
- `PUT` on the same resource: exactly multipart `file`, `revision`,
  `operation_id`. Original bytes up to 5 MiB; the shared decoder determines MIME.
- `DELETE`: JSON with `revision` and `operation_id`; leaves a versioned tombstone.
- `GET .../portrait/content?revision=<rewizja>`: authorized original bytes,
  `Cache-Control: no-store`, `nosniff` and revision ETag. Query is optional;
  a stale revision yields 409 instead of another image.
- `GET .../portrait/thumbnail?revision=<rewizja>`: WebP up to 256 px per
  side, correct EXIF orientation, preserved transparency, no upscaling.
  The thumbnail has its own byte ETag; query checks the original's revision and the same
  current access. The editor/character database use this resource instead of a full image.
  The [shared pipeline and durable cache](IMAGE_DERIVATIVES.md) also handle old data
  without overwriting it, and downloaded VNDB avatars without additional external requests.

`portrait` is null or `{revision,mime,size,sha256}`. Character IDs have 32 lowercase
hex characters. Revision has 64; operation_id contains 16–128 alphanumeric characters,
underscores or hyphens. [Portrait OpenAPI](../../schemas/character-portraits.openapi.json),
[speaker OpenAPI](../../schemas/speakers.openapi.json).

Reads check current project access; an authorized guest may view
portraits. Writes require an active administrator, CSRF and permitted origin.
Errors: 400 contract/decoder, 401/403 access, 404 project/character/image,
409 revision or operation_conflict, 413 limits, 503 database/decoder unavailable.

## Atomicity and collaboration

Decoding before the transaction checks PNG/JPEG/WebP/GIF, dimensions, frames and
pixel budget. A short write then rechecks permissions and character.
Version, image and receipt publish together in SQLite; failure rolls back everything.
Two authors using the same revision have at most one winner. Returning to
an earlier image does not restore an earlier revision.

An exact operation_id retry with the same bytes and revision returns
the persisted result. The same ID for another command yields operation_conflict.
Deleting a character tombstones its image; later restoring the ID neither
exposes the old image nor permits an old upload to apply.

Mapping several speaker spellings to one character gives one portrait/context.
Rewriting the source name without changing its mapping does not transfer the image.
An alias is an approved name variant for context; dialogue mapping
is a separate unambiguous `speakers` field.

## Migration and backup

V36 preserves all previous rows, assigning stable IDs.
Unambiguous names map speakers; duplicates remain unassigned with a report.
Bootstrap, after the former image adoption, moves approved `.avatars-v2` files
into canonical blobs. Images without a configured character receive an explicit
owner. Ambiguity does not select an arbitrary row; the report retains
candidates. Canonical images/tombstones are not overwritten from the source.

Adoption commits configuration, portraits and a per-project marker in one
transaction. Restart checks the marker without reading old files.
Originals remain migration evidence. Current backups must include a consistent
database; `postacie` files alone do not contain new portraits.

Tests: `test_project_enrichment.py` and `test_speaker_avatars.py` use
temporary databases and local images; they call no external API.
