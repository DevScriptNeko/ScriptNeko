"""Private, disposable image derivatives shared by every image surface.

Original bytes remain owned by their existing repositories. This bounded cache
is not a public file server and must only be called after resource authorization.
Deleting it is safe: existing originals regenerate thumbnails on their next read.
"""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import logging
import sqlite3
from threading import Lock
from time import time

from PIL import Image, ImageOps

from scriptneko.paths import within
from scriptneko.services.edits import EditError
from .image_validation import FORMATS, check_dimensions, decoder_slot, validate_upload

PROFILES = {'portrait': 256, 'cover': 640, 'attachment': 256,
            'graphic-thumbnail': 320, 'graphic-preview': 1600}
PIPELINE = 'webp-v1'  # Change whenever sizing, orientation or encoding changes.
MAX_CACHE_BYTES = 256 * 1024 * 1024
MAX_CACHE_ENTRIES = 4096
MAX_DERIVATIVE_BYTES = 8 * 1024 * 1024
logger = logging.getLogger(__name__)


class ImageDerivatives:
    def __init__(self, data_root):
        self.data_root = data_root
        # Bounded locks deduplicate concurrent requests without retaining source
        # images or allocating one permanent lock per imported character.
        self._locks = [Lock() for _ in range(32)]

    @contextmanager
    def _cache(self):
        path = within(self.data_root, 'cache', 'image-derivatives.sqlite3')
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path, timeout=2)
        try:
            connection.execute('''CREATE TABLE IF NOT EXISTS derivatives (
                source_digest TEXT NOT NULL, profile TEXT NOT NULL,
                content BLOB NOT NULL, digest TEXT NOT NULL, used_at REAL NOT NULL,
                PRIMARY KEY(source_digest,profile))''')
            yield connection
            connection.commit()
        finally:
            connection.close()

    def _read(self, source_digest, profile):
        try:
            with self._cache() as connection:
                row = connection.execute('''SELECT content,digest FROM derivatives
                    WHERE source_digest=? AND profile=?''', (source_digest, profile)).fetchone()
                if row is None:
                    return None
                data, digest = row
                # A damaged disposable cache never becomes a damaged download.
                if (not isinstance(data, bytes) or len(data) > MAX_DERIVATIVE_BYTES
                        or data[:4] != b'RIFF' or data[8:12] != b'WEBP'
                        or sha256(data).hexdigest() != digest):
                    connection.execute('DELETE FROM derivatives WHERE source_digest=? AND profile=?',
                                       (source_digest, profile))
                    return None
                connection.execute('UPDATE derivatives SET used_at=? WHERE source_digest=? AND profile=?',
                                   (time(), source_digest, profile))
                return data, 'image/webp', digest
        except (OSError, ValueError, sqlite3.Error):
            # Original image commands must not fail because an expendable cache
            # is unavailable. The bounded derivative is still served/generated.
            logger.warning('Image derivative cache unavailable; regenerating thumbnail')
            return None

    def _store(self, source_digest, profile, data, digest):
        try:
            with self._cache() as connection:
                connection.execute('INSERT OR REPLACE INTO derivatives VALUES (?,?,?,?,?)',
                                   (source_digest, profile, data, digest, time()))
                count, size = connection.execute('SELECT count(*),coalesce(sum(length(content)),0) FROM derivatives').fetchone()
                if count > MAX_CACHE_ENTRIES or size > MAX_CACHE_BYTES:
                    for old_source, old_profile, length in connection.execute(
                            'SELECT source_digest,profile,length(content) FROM derivatives ORDER BY used_at').fetchall():
                        if count <= MAX_CACHE_ENTRIES and size <= MAX_CACHE_BYTES:
                            break
                        connection.execute('DELETE FROM derivatives WHERE source_digest=? AND profile=?',
                                           (old_source, old_profile))
                        count, size = count - 1, size - length
        except (OSError, ValueError, sqlite3.Error):
            logger.warning('Image derivative cache unavailable; thumbnail was not persisted')

    @staticmethod
    def _render(data, edge, *, validated):
        if not validated:
            validate_upload(data)
        with decoder_slot():
            return ImageDerivatives._render_pixels(data, edge)

    @staticmethod
    def _render_pixels(data, edge):
        try:
            with Image.open(BytesIO(data), formats=FORMATS) as image:
                # The small static portrait/cover is deliberately the first
                # animation frame; animated originals remain available intact.
                check_dimensions(image)
                image.seek(0)
                image.load()
                with ImageOps.exif_transpose(image) as oriented:
                    mode = 'RGBA' if 'A' in oriented.getbands() or 'transparency' in oriented.info else 'RGB'
                    with oriented.convert(mode) as pixels:
                        pixels.thumbnail((edge, edge), Image.Resampling.LANCZOS)
                        with BytesIO() as output:
                            # Save only pixels: remove GPS, camera and other EXIF
                            # metadata from thumbnails while retaining originals.
                            pixels.save(output, 'WEBP', quality=86, method=4, exif=b'', icc_profile=b'', xmp=b'')
                            return output.getvalue()
        except Image.DecompressionBombError as error:
            raise EditError('too_large', 'Image dimensions exceed the decoder limit') from error
        except (OSError, ValueError, SyntaxError, EOFError) as error:
            raise EditError('invalid', 'Image cannot be converted to a thumbnail') from error

    def thumbnail(self, data, profile, *, validated=False):
        """Return (bytes, MIME, representation digest); never upscale originals.

        ``validated=True`` is only for the already decoded upload/import path.
        Cache misses for historical originals use the full shared decode policy.
        """
        maximum = 32 * 1024 * 1024 if profile in {'graphic-thumbnail', 'graphic-preview'} else 8 * 1024 * 1024
        if profile not in PROFILES or not isinstance(data, bytes) or not data or len(data) > maximum:
            raise EditError('invalid', 'Supported bounded image and thumbnail profile required')
        source_digest = sha256(data).hexdigest()
        cache_profile = f'{profile}:{PROFILES[profile]}:{PIPELINE}'
        with self._locks[int(source_digest[:8], 16) % len(self._locks)]:
            cached = self._read(source_digest, cache_profile)
            if cached is not None:
                return cached
            result = self._render(data, PROFILES[profile], validated=validated)
            digest = sha256(result).hexdigest()
            self._store(source_digest, cache_profile, result, digest)
            return result, 'image/webp', digest
