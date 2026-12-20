# SPDX-License-Identifier: GPL-3.0-only
"""Real decoders, bounded animations, corrupt pixels and preservation of bytes."""
from base64 import b64decode
from io import BytesIO
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

from PIL import Image

from scriptneko.adapters import image_validation as images
from scriptneko.adapters.attachment_images import AttachmentImages
from scriptneko.adapters.image_derivatives import ImageDerivatives
from scriptneko.services.edits import EditError


def picture(format='PNG', *, size=(8, 8), frames=1):
    with BytesIO() as output:
        pictures = [Image.new('RGB', size, (i * 2, 70, 130)) for i in range(frames)]
        try:
            options = dict(save_all=True, append_images=pictures[1:], duration=30) if frames > 1 else {}
            if format == 'WEBP':
                options['lossless'] = True  # Lossy encoding can merge these distinct frames.
            pictures[0].save(output, format=format, **options)
            return output.getvalue()
        finally:
            for image in pictures:
                image.close()


def png(width, height, pixels=b'\0'):
    def chunk(kind, value):
        return struct.pack('!I', len(value)) + kind + value + struct.pack('!I', zlib.crc32(kind + value))
    return (b'\x89PNG\r\n\x1a\n'
            + chunk(b'IHDR', struct.pack('!IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b''))


class ImageValidationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.attachments = AttachmentImages(None, ImageDerivatives(temporary.name).thumbnail)

    def rejected(self, data, code):
        with self.assertRaises(EditError) as error:
            images.validate_upload(data)
        self.assertEqual(error.exception.code, code)

    def test_supported_formats_and_animation_keep_original_bytes(self):
        for format, mime, extension in [('PNG', 'image/png', '.png'), ('JPEG', 'image/jpeg', '.jpg'),
                                        ('WEBP', 'image/webp', '.webp'), ('GIF', 'image/gif', '.gif')]:
            for frames in ((1, 3) if format != 'JPEG' else (1,)):
                with self.subTest(format=format, frames=frames):
                    data = picture(format, frames=frames)
                    with Image.open(BytesIO(data)) as image:
                        self.assertEqual(getattr(image, 'n_frames', 1), frames)
                    self.assertEqual(images.validate_upload(data), mime)
                    self.assertEqual(self.attachments.prepare(BytesIO(data), 'camera.jpg'), (data, extension))

    def test_headers_and_unsupported_payloads_are_not_images(self):
        for data in (b'', b'<svg/>', b'\x89PNG\r\n\x1a\nbroken', b'\xff\xd8\xffbroken',
                     b'GIF89abroken', b'RIFF1234WEBPbroken', picture('BMP')):
            with self.subTest(data=data[:12]):
                self.rejected(data, 'invalid')

    def test_png_crc_and_pixel_stream_are_both_checked(self):
        bad_crc = b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=')
        self.rejected(bad_crc, 'invalid')
        # Valid chunk checksums and compressed stream, but insufficient pixels.
        incomplete = png(8, 8)
        with Image.open(BytesIO(incomplete)) as image:
            image.verify()
        self.rejected(incomplete, 'invalid')
        self.assertEqual(images.validate_upload(picture()), 'image/png')

    def test_truncated_pixels_and_later_animation_frame_are_rejected(self):
        for format in ('PNG', 'JPEG', 'WEBP', 'GIF'):
            with self.subTest(format=format):
                data = picture(format, frames=3 if format == 'GIF' else 1)
                self.rejected(data[:-12], 'invalid')

    def test_dimensions_rejected_before_allocating_declared_pixels(self):
        for width, height in ((8193, 1), (1, 8193), (4001, 4000), (100000, 100000)):
            with self.subTest(size=(width, height)):
                self.rejected(png(width, height), 'too_large')
        self.assertEqual(images.validate_upload(picture(size=(8192, 1))), 'image/png')

    def test_frame_limit_includes_every_frame_and_total_pixel_budget(self):
        self.assertEqual(images.validate_upload(picture('GIF', frames=100)), 'image/gif')
        self.rejected(picture('GIF', frames=101), 'too_large')
        for format in ('PNG', 'GIF', 'WEBP'):
            with self.subTest(format=format), patch.object(images, 'MAX_TOTAL_PIXELS', 128):
                self.assertIsNotNone(images.validate_upload(picture(format, frames=2)))
                self.rejected(picture(format, frames=3), 'too_large')

    def test_native_pool_is_independent_and_still_validates_pixels(self):
        from scriptneko.adapters.graphic_images import GraphicImages
        native = GraphicImages(None)
        data = picture()
        with images._decoders, images._decoders:
            result = native.prepare(BytesIO(data), 'a.png', warm_thumbnail=False, _validated={})
            self.assertEqual(result['content'], data)
            with self.assertRaises(EditError):
                native.prepare(BytesIO(data[:36]), 'a.png', warm_thumbnail=False, _validated={})

    def test_graphic_validation_rejects_animation_bad_crc_and_incomplete_pixels_before_caching(self):
        from scriptneko.adapters.graphic_images import GraphicImages
        graphics = GraphicImages(None)
        animation = picture('PNG', frames=2)
        self.assertEqual(images.validate_upload(animation), 'image/png')
        data = picture()
        crc = data.index(b'IDAT') + 4
        crc += int.from_bytes(data[crc - 8:crc - 4], 'big')
        damaged = data[:crc] + bytes([data[crc] ^ 1]) + data[crc + 1:]
        for raw in (animation, damaged, png(8, 8)):
            for memo in (None, {}):
                with self.subTest(length=len(raw), native=memo is not None), self.assertRaises(EditError) as error:
                    graphics.prepare(BytesIO(raw), 'a.png', warm_thumbnail=False, _validated=memo)
                self.assertEqual(error.exception.code, 'invalid')
                self.assertFalse(memo)

    def test_import_sizing_honors_linux_container_and_parent_memory_limits(self):
        from pathlib import Path
        from types import SimpleNamespace
        from scriptneko.adapters import native_graphic_capacity as capacity
        gib = 1024**3
        data = {
            '/proc/meminfo': f'MemAvailable: {64 * 1024**2} kB',
            '/proc/self/cgroup': '0::/services/translator',
            '/sys/fs/cgroup/services/memory.max': str(10 * gib),
            '/sys/fs/cgroup/services/memory.current': str(9 * gib),
            '/sys/fs/cgroup/services/translator/memory.max': 'max',
        }
        with patch.object(capacity, 'os', SimpleNamespace(name='posix', cpu_count=lambda: 16)), patch.object(
                capacity, 'sys', SimpleNamespace(platform='linux')), patch.object(
                Path, 'is_file', lambda p: p.as_posix() in data), patch.object(
                Path, 'read_text', lambda p, *args: data[p.as_posix()]):
            self.assertEqual(capacity._available_memory(), gib)
            self.assertEqual(capacity.image_workers(), (1, 1))
            data['/sys/fs/cgroup/services/memory.max'] = 'max'
            self.assertEqual(capacity.image_workers(), (8, 8))
            data['/proc/self/cgroup'] = '5:cpu,memory:/apps'
            self.assertEqual(capacity.image_workers(), (4, 2))

    def test_worker_count_respects_available_memory_and_cpus(self):
        from scriptneko.adapters import native_graphic_capacity as capacity
        for cores, ram, expected in ((16, 110, (8, 8)), (8, 20, (6, 6)), (16, 5, (4, 4)),
                                     (8, 6, (4, 4)), (8, 4, (3, 3)),
                                     (4, 5, (2, 2)), (8, 3, (2, 2)), (6, 4, (3, 3)),
                                     (16, 1, (1, 1)), (16, 10, (4, 4)), (4, 30, (4, 2)),
                                     (16, None, (4, 2)), (1, None, (1, 1))):
            free = ram * 1024**3 if ram is not None else None
            with self.subTest(cores=cores, free=free), patch.object(capacity.os, 'process_cpu_count',
                    return_value=cores, create=True), patch.object(capacity, '_available_memory', return_value=free):
                self.assertEqual(capacity.image_workers(), expected)

    def test_saturated_decoder_budget_fails_without_consuming_another_slot(self):
        with images._decoders, images._decoders:
            self.rejected(picture(), 'unavailable')
        self.assertEqual(images.validate_upload(picture()), 'image/png')


if __name__ == '__main__':
    unittest.main()
