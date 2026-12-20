# UI image derivatives

The original image and the UI thumbnail are deliberate representations of one
authorized resource. Originals remain byte-for-byte in their current project
repositories; command SHA-256, revision, receipt and retry semantics still bind
those originals. CSS resizing is not a thumbnail pipeline.

| Surface | UI resource | Maximum edge |
| --- | --- | --- |
| Character portrait | `GET /api/v1/projects/{project_id}/characters/{character_id}/portrait/thumbnail?revision=...` | 256 px |
| Project cover | `GET /api/v1/projects/{project_id}/cover/thumbnail?revision=...` | 640 px |
| Dialogue attachment | `GET /api/v1/projects/{project_id}/entries/{entry_id}/attachments/{attachment_id}/thumbnail` | 256 px |

Portrait and cover revision queries are optional and validate the current
**original** resource revision. Invalid queries are 400, stale revisions are 409.
Attachments accept no query. The response is a static `image/webp`, with
`Cache-Control: no-store`, `nosniff`, and ETag equal to the SHA-256 of the actual
thumbnail bytes. Each request reuses original-resource authorization; an image
URL grants no access. Membership/guest revocation, retirement, missing character
and deleted attachment checks apply before any cache read.

The dialogue gallery and full image reads use the existing `/content` resources.
Metadata `mime`, `size` and `sha256` describe originals, not their thumbnails.
Do not overwrite them with derivative metadata or use a thumbnail as upload
retry evidence. The project-card, saved-cover preview, character portrait and
attachment preview UI all request the smaller representation.

`adapters/image_derivatives.py` is shared by every surface through the bootstrap
composition. The services receive its `thumbnail` callable; they neither import
Pillow nor access a cache path. Upload/import validation first decodes the image
under the shared pixel/frame budgets. Prewarming then applies EXIF orientation,
fits within the profile while preserving aspect ratio and avoiding upscaling,
keeps transparency, removes image metadata, and encodes WebP at quality 86.
Animated images use their first frame for UI thumbnails; full originals retain
their animation. `image_validation.decoder_slot` bounds validation and rendering
to two concurrent decoders with a two-second wait.

Uploads prepare thumbnails before original-image writes; VNDB and other reviewed
imports prepare them before acquiring a project write transaction. Historical
images regenerate on the first thumbnail read. There is no destructive backfill,
new core database migration, second original-image authority or external call.
Historical cache misses use the full shared decode policy, including every frame.

Catalogue-plugin previews use the public SDK 2.4 method
`host.enrichment.image_thumbnail(original_bytes, 'portrait' | 'cover')`.
It returns typed `ImageThumbnail` data, MIME and representation SHA-256 from
the same cache and decoder. The scoped facade requires `enrichment.prepare`,
an active administrator's action and current project authorization when a
project is supplied. Global new-project previews remain actor-bound. VNDB keeps
the original CDN cache for import and sends only the small preview to its panel;
neither path adds a source request. See [public enrichment](PROJECT_ENRICHMENT.md).

The private, disposable cache is `<data-dir>/cache/image-derivatives.sqlite3`.
It stores only the UI bytes, keyed by original SHA-256, profile, edge and pipeline
version. Restarted instances reuse them. Change `PIPELINE` when orientation or
encoding semantics change; edge changes automatically select a new key. A bounded
set of locks coalesces concurrent requests for identical bytes. Cache corruption
is detected by the representation digest and rebuilt. Cache read/write failures
still generate and serve a bounded thumbnail, without falling back to full-size
originals. The cache evicts the least recently used records over 4096 entries or
256 MiB of image payload; it is shared between identical images and remains
independent of project transaction/receipt correctness. Removing it is safe and
it is unnecessary in installation backups.

Tests use local generated images and disposable data directories. They cover
dimensions, no upscaling, EXIF orientation, alpha, animation, cache reuse after
restart, source replacement, corruption, budgets, concurrency, unavailable cache,
prewarming, original-byte preservation, CAS, receipts and current resource access.
