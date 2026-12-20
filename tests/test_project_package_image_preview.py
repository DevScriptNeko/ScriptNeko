"""Image preview keeps upload guards while indexing every graphics edge once."""
from hashlib import sha256
from io import BytesIO
import unittest
from unittest.mock import patch
import zipfile

from PIL import Image

from scriptneko.project_packages import PackageError, PackageEngine


def image_bytes(size=(9, 7), *, format='PNG', animated=False):
    output = BytesIO()
    image = Image.new('RGB', size, (22, 45, 87))
    options = {}
    if animated:
        options = dict(save_all=True, append_images=[Image.new('RGB', size, (90, 60, 15))])
    image.save(output, format=format, **options)
    return output.getvalue()


class CountedRows(list):
    def __init__(self, values):
        super().__init__(values)
        self.visits = 0

    def __iter__(self):
        for value in super().__iter__():
            self.visits += 1
            yield value


class PackageImagePreviewTests(unittest.TestCase):
    def validate(self, blobs, *, graph_rows=(), other=None, descriptors=None):
        sections = dict(translator_editor_attachments=[], project_covers=[],
                        character_portraits=[], task_attachments=[],
                        project_graphic_blobs=graph_rows)
        sections.update(other or {})
        files = {name: dict(size=len(raw), sha256=sha256(raw).hexdigest(), kind='blob')
                 for name, raw in blobs.items()}
        for name, value in (descriptors or {}).items():
            files[name].update(value)
        archive_bytes = BytesIO()
        with zipfile.ZipFile(archive_bytes, 'w') as archive:
            for name, raw in blobs.items():
                archive.writestr(name, raw)
        archive_bytes.seek(0)
        with zipfile.ZipFile(archive_bytes) as archive:
            PackageEngine._validate_images(archive, dict(files=files), sections)

    @staticmethod
    def row(asset, size=(9, 7), mime='image/png'):
        return dict(content=dict(asset=asset), width=size[0], height=size[1], mime=mime)

    def test_large_graphics_inventory_is_visited_once_and_every_image_is_decoded(self):
        count = 512
        blobs = {f'assets/{number}.bin': image_bytes((9 + number % 3, 7)) for number in range(count)}
        rows = CountedRows([self.row(name, (9 + number % 3, 7)) for number, name in enumerate(blobs)])
        from scriptneko.adapters.image_validation import validate_upload
        with patch('scriptneko.adapters.image_validation.validate_upload', wraps=validate_upload) as decode:
            self.validate(blobs, graph_rows=rows)
        self.assertEqual(rows.visits, count)
        self.assertEqual(decode.call_count, count)

    def test_shared_graphic_bytes_validate_all_dimension_declarations(self):
        asset = 'assets/shared.bin'
        raw = image_bytes()
        self.validate({asset: raw}, graph_rows=[self.row(asset), self.row(asset)])
        with self.assertRaisesRegex(PackageError, 'dimensions'):
            self.validate({asset: raw}, graph_rows=[self.row(asset), self.row(asset, (10, 7))])

    def test_shared_graphic_and_portrait_bytes_validate_each_mime_declaration(self):
        asset = 'assets/shared.bin'
        self.validate({asset: image_bytes()}, graph_rows=[self.row(asset)],
                      other=dict(character_portraits=[dict(content=dict(asset=asset), mime='image/png')]))
        with self.assertRaisesRegex(PackageError, 'MIME declaration'):
            self.validate({asset: image_bytes()}, graph_rows=[self.row(asset)],
                          other=dict(character_portraits=[dict(content=dict(asset=asset), mime='image/jpeg')]))

    def test_non_graphic_images_keep_existing_attachment_and_cover_validation(self):
        attachment, cover = 'attachments/17/example.png', 'assets/cover.bin'
        self.validate({attachment: image_bytes(), cover: image_bytes(format='JPEG')},
                      other=dict(translator_editor_attachments=[dict(entry_id=17, filename='example.png')],
                                 project_covers=[dict(content=dict(asset=cover), mime='image/jpeg')]))

    def test_animated_png_graphic_is_rejected(self):
        asset = 'assets/animated.bin'
        with self.assertRaisesRegex(PackageError, 'Animated PNG'):
            self.validate({asset: image_bytes(animated=True)}, graph_rows=[self.row(asset)])

    def test_damaged_image_and_checksum_tampering_are_rejected(self):
        asset = 'assets/damaged.bin'
        raw = bytearray(image_bytes())
        raw[-5] ^= 1
        with self.assertRaises(PackageError):
            self.validate({asset: bytes(raw)}, graph_rows=[self.row(asset)])
        with self.assertRaisesRegex(PackageError, 'checksum'):
            self.validate({asset: image_bytes()}, graph_rows=[self.row(asset)],
                          descriptors={asset: dict(sha256='0' * 64)})

    def test_byte_limit_is_enforced_before_decoding(self):
        asset = 'assets/large.bin'
        with patch('scriptneko.adapters.image_validation.validate_upload', side_effect=AssertionError('Must not decode')):
            with self.assertRaisesRegex(PackageError, 'upload limits'):
                self.validate({asset: image_bytes()}, graph_rows=[self.row(asset)],
                              descriptors={asset: dict(size=32 * 1024**2 + 1)})


if __name__ == '__main__':
    unittest.main()
