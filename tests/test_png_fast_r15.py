"""Lossless large RGBA views, bounded PNG Up compression and Pillow compatibility."""
from importlib.util import find_spec
from io import BytesIO
from random import Random
import sys
import unittest
from unittest.mock import patch
import zlib

from PIL import Image

from scriptneko.game_assets import raster
from scriptneko.sdk import GameAssetError, RasterImageCodec, decode_png_rgba, encode_rgba_png


def pillow_png(width, height, pixels):
    output = BytesIO()
    with Image.frombuffer("RGBA", (width, height), pixels, "raw", "RGBA", 0, 1) as image:
        image.save(output, format="PNG", compress_level=1)
    return output.getvalue()


class FastPngTests(unittest.TestCase):
    @unittest.skipUnless(find_spec("numpy"), "optional NumPy acceleration")
    def test_up_filter_across_blocks_and_partial_final_block(self):
        width, height = 593, 457
        stride = width * 4
        pixels = b"\xff\x01\x80\x00" + Random(15).randbytes(stride * height - 4)
        with patch.object(Image, "frombuffer", side_effect=AssertionError("unexpected fallback")):
            png = encode_rgba_png(width, height, pixels)
        self.assertIs(type(png), bytes)
        with Image.open(BytesIO(png)) as image:
            image.verify()  # Independent PNG chunk CRC validation.
        self.assertEqual(decode_png_rgba(png), (width, height, pixels))
        chunks = raster._png_chunks(png)[3]
        data = b"".join(payload for kind, payload, _ in chunks if kind == b"IDAT")
        stream = zlib.decompressobj()
        rows = stream.decompress(data)
        self.assertTrue(stream.eof)
        self.assertFalse(stream.unused_data)
        self.assertEqual(len(rows), (stride + 1) * height)
        self.assertEqual(rows[::stride + 1], b"\x02" * height)
        self.assertEqual(rows[1:stride + 1], pixels[:stride])

    def test_size_and_immutable_input_checks_precede_acceleration(self):
        with patch.object(raster, "_encode_png_up", side_effect=AssertionError("unexpected fast path")):
            for pixels in (bytearray(256 * 256 * 4), b"too short"):
                with self.assertRaises(GameAssetError):
                    encode_rgba_png(256, 256, pixels)
            with self.assertRaises(GameAssetError):
                encode_rgba_png(8193, 10, bytes(8193 * 10 * 4))
            self.assertEqual(encode_rgba_png(1, 1, bytes(4)), pillow_png(1, 1, bytes(4)))
            with patch.object(raster, "MAX_SINGLE_VIEW_PIXELS", 65535):
                pixels = bytes(256 * 256 * 4)
                self.assertEqual(encode_rgba_png(256, 256, pixels), pillow_png(256, 256, pixels))

    def test_optional_dependency_and_encoder_failure_preserve_pillow_output(self):
        pixels = b"\xc0\xab\x74\x00" * (256 * 256)
        reference = pillow_png(256, 256, pixels)
        with patch.dict(sys.modules, {"numpy": None}):
            self.assertEqual(encode_rgba_png(256, 256, pixels), reference)
        for error in (MemoryError(), zlib.error("compression failed")):
            with self.subTest(error=type(error)), patch.object(raster, "_encode_png_up", side_effect=error):
                self.assertEqual(encode_rgba_png(256, 256, pixels), reference)

    @unittest.skipUnless(find_spec("numpy"), "optional NumPy acceleration")
    def test_oversized_stream_retries_pillow_with_the_same_limit(self):
        pixels = b"\xc0\xab\x74\x00" * (256 * 256)
        reference = pillow_png(256, 256, pixels)
        with patch.object(raster, "MAX_PNG_BYTES", len(reference)), patch.object(zlib, "compressobj") as make:
            make.return_value.compress.return_value = bytes(len(reference))
            self.assertEqual(encode_rgba_png(256, 256, pixels), reference)
            make.assert_called_once_with(level=1)
            make.return_value.flush.assert_not_called()
        with patch.object(raster, "MAX_PNG_BYTES", 64), self.assertRaises(GameAssetError) as error:
            encode_rgba_png(256, 256, pixels)
        self.assertEqual(error.exception.code, "limit")

    @unittest.skipUnless(find_spec("numpy"), "optional NumPy acceleration")
    def test_old_and_new_views_preserve_unchanged_native_and_export_edits(self):
        pixels = b"\x01\x10\xf1\x00" * (256 * 256)
        old = pillow_png(256, 256, pixels)
        new = encode_rgba_png(256, 256, pixels)
        self.assertNotEqual(old, new)
        edited = b"\x00\x01\x02\x00" + pixels[4:]
        replacement = encode_rgba_png(256, 256, edited)
        config = {"format": "png"}
        for native, equivalent in ((old, new), (new, old)):
            codec = RasterImageCodec("example:raster")
            document = codec.decode(native, config)
            self.assertIs(codec.encode(document, {"0": equivalent}, config), native)
            output = codec.encode(document, {"0": replacement}, config)
            self.assertEqual(decode_png_rgba(output), (256, 256, edited))
            self.assertEqual(codec.decode(output, config).frames[0].frame_id, "0")
