# Image validation before persistence

Speaker avatars/dialogue attachments share
`src/scriptneko/adapters/image_validation.py`. After authorization/byte limits,
Pillow decodes new images before avatar staging or attachment reservation.
Decoding runs outside SQLite write transactions. No new endpoint/alternative
publication path is introduced.

## Contract

| Property | Limit |
|---|---|
| Format | PNG including APNG, JPEG, WebP, GIF |
| Upload bytes | Avatar5 MiB; attachment8 MiB |
| Image/frame side | 8192 px |
| Pixels/frame | 16,000,000 |
| Frame count | 100 |
| Total pixels/all frames | 64,000,000 |
| Concurrent decodes | 2/process; max 2 s waiting for a slot |

Extension must be allowlisted. Attachment MIME/target extension come from actual
format, not client claims. Adapter first validates structure, including PNG CRC,
then reopens and decodes every frame. `verify()` alone does not replace pixel
decoding; reopening after verification follows [Pillow's contract](https://pillow.readthedocs.io/en/stable/reference/open_files.html).
It does not request n_frames, which scans an entire animation for some formats.
Frame/total-pixel limits are checked before loading the next frame.

Existing API errors:

- 400 `invalid`: malformed/disallowed image, including signature-only data.
- 413 `too_large`: byte, dimension, frame or aggregate-pixel limit.
- 503 `unavailable`: both decoder slots busy for more than 2 s; user may retry upload.

Rejection creates no file, reservation or event; previous avatar remains. Further
publication, reauthorization, transactions and acknowledgements:
[avatars](SPEAKER_AVATARS.md),[attachments](ATTACHMENTS.md).

## Compatibility and limits

Valid images retain original bytes, animation, metadata including EXIF. No
resizing, metadata stripping or re-encoding. Attachment fingerprint/retry still
bind exact client bytes. Decoder-accepted trailing data is not removed.
This validates decodability/work budgets, not metadata sanitization.

Historical images are neither rewritten nor scanned on list/read. Those paths
retain byte limits, signature detection, authorization/nosniff; old malformed files
may need replacement. No DB migration. HEIC, AVIF, SVG unsupported.

Semaphore bounds in-process concurrency; each server process has two slots.
Pixel limits are not hard RAM/CPU-time bounds, and decoding is not process-isolated.
Global Pillow truncation/warning/decompression-bomb settings are unchanged.

Pillow is a pyproject.toml runtime dependency; pinned versions/hashes live in
uv.lock/exported requirements.txt. Recorded lock12.3.0 declares MIT-CMU/LICENSE.
Installer retains package licensing information; decoder source is not copied
into the repository. Binary redistribution must also retain bundled wheel
library notices; this alone does not decide the application's own license/R03.

## Acceptance

test_image_validation.py uses real decoders for all 4 formats, PNG/GIF/WebP
animation, bad CRC/pixel streams, truncation, dimension/frame boundaries and occupied
decoder slots. Lossless WebP fixtures avoid similar-frame merging by encoders.
Local/team test_attachments.py/test_speaker_avatars.py verify pre-write/reservation
rejection, old-avatar preservation, limits and format roundtrips. UI checks actual
bad-upload errors, valid-file retry and draft retention. Installation scope/results:
[PROGRESS](../implementation/PROGRESS.md).
