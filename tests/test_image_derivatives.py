"""No network: real image decoding, persistent cache, budgets and concurrency."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
from scriptneko.adapters import image_derivatives as derivatives
from scriptneko.adapters.image_validation import _decoders
from scriptneko.services.edits import EditError
from test_image_validation import picture, png


class ImageDerivativeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.images = derivatives.ImageDerivatives(self.temporary.name)

    def decoded(self, result):
        data, mime, digest = result
        self.assertEqual(mime, 'image/webp')
        self.assertEqual(digest, sha256(data).hexdigest())
        return Image.open(BytesIO(data))

    def test_formats_profiles_no_upscale_and_unchanged_originals(self):
        for format in ('PNG', 'JPEG', 'GIF', 'WEBP'):
            source = picture(format, size=(1200, 600), frames=2 if format == 'GIF' else 1)
            original = sha256(source).hexdigest()
            for profile, edge in derivatives.PROFILES.items():
                with self.subTest(format=format, profile=profile), self.decoded(self.images.thumbnail(source, profile)) as image:
                    expected_edge = min(edge, 1200)
                    self.assertEqual(image.size, (expected_edge, expected_edge // 2))
                    self.assertEqual(getattr(image, 'n_frames', 1), 1)
                self.assertEqual(sha256(source).hexdigest(), original)
        with self.decoded(self.images.thumbnail(picture(size=(11, 7)), 'portrait')) as image:
            self.assertEqual(image.size, (11, 7))

    def test_exif_orientation_transparency_and_metadata_removal(self):
        with Image.new('RGB', (800, 400), 'red') as source, BytesIO() as output:
            exif = Image.Exif()
            exif[274], exif[315] = 6, 'Private camera owner'
            source.save(output, 'JPEG', exif=exif)
            with self.decoded(self.images.thumbnail(output.getvalue(), 'portrait')) as image:
                self.assertEqual(image.size, (128, 256))
                self.assertEqual(dict(image.getexif()), {})
                self.assertNotIn('exif', image.info)
        with Image.new('RGBA', (400, 800), (255, 0, 0, 0)) as source, BytesIO() as output:
            source.save(output, 'PNG')
            with self.decoded(self.images.thumbnail(output.getvalue(), 'portrait')) as image:
                self.assertEqual(image.mode, 'RGBA')
                self.assertEqual(image.getpixel((10, 10))[3], 0)

    def test_persistent_cache_reuses_bytes_and_binds_source_and_profile(self):
        source = picture(size=(1000, 500))
        first = self.images.thumbnail(source, 'portrait')
        restarted = derivatives.ImageDerivatives(self.temporary.name)
        with patch.object(restarted, '_render', side_effect=AssertionError('Cache must prevent decoding')):
            self.assertEqual(restarted.thumbnail(source, 'portrait'), first)
        with self.decoded(restarted.thumbnail(source, 'cover')) as image:
            self.assertEqual(image.size, (640, 320))
        changed = picture(size=(1000, 600))
        self.assertNotEqual(restarted.thumbnail(changed, 'portrait'), first)

    def test_corrupted_disposable_cache_regenerates_and_respects_budgets(self):
        source = picture(size=(400, 200))
        expected = self.images.thumbnail(source, 'portrait')
        with self.images._cache() as connection:
            connection.execute("UPDATE derivatives SET content=x'52494646'")
        self.assertEqual(self.images.thumbnail(source, 'portrait'), expected)
        with patch.object(derivatives, 'MAX_CACHE_ENTRIES', 2), patch.object(derivatives, 'MAX_CACHE_BYTES', 400):
            for width in range(700, 710):
                self.images.thumbnail(picture(size=(width, 600)), 'cover')
        with self.images._cache() as connection:
            count, size = connection.execute('SELECT count(*),coalesce(sum(length(content)),0) FROM derivatives').fetchone()
        self.assertLessEqual(count, 2)
        self.assertLessEqual(size, 400)

    def test_cache_failure_serves_small_image_and_does_not_return_original(self):
        source = picture(size=(1000, 500))
        with patch.object(self.images, '_cache', side_effect=sqlite3.OperationalError('unavailable')):
            with self.decoded(self.images.thumbnail(source, 'portrait')) as image:
                self.assertEqual(image.size, (256, 128))

    def test_invalid_historical_images_and_saturated_decode_are_bounded(self):
        for data, code in ((b'<svg/>', 'invalid'), (picture()[:-12], 'invalid'),
                           (png(8193, 1), 'too_large'), (png(4001, 4000), 'too_large')):
            with self.subTest(code=code), self.assertRaises(EditError) as error:
                self.images.thumbnail(data, 'portrait')
            self.assertEqual(error.exception.code, code)
        with _decoders, _decoders, self.assertRaises(EditError) as error:
            self.images.thumbnail(picture(), 'portrait')
        self.assertEqual(error.exception.code, 'unavailable')
        with self.assertRaises(EditError):
            self.images.thumbnail(picture(), '../other')

    def test_parallel_same_image_is_rendered_once(self):
        source = picture(size=(1000, 500))
        with patch.object(self.images, '_render', wraps=self.images._render) as render:
            with ThreadPoolExecutor(max_workers=8) as executor:
                values = list(executor.map(lambda _: self.images.thumbnail(source, 'portrait'), range(16)))
            self.assertEqual(render.call_count, 1)
        self.assertTrue(all(value == values[0] for value in values))
