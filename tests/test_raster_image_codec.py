"""Public SDK raster helpers and RIFF/WebP framing, metadata and exact pixels."""
from dataclasses import replace
from io import BytesIO
import struct
import unittest
from unittest.mock import patch
import zlib

from PIL import Image

import scriptneko.sdk as sdk
from scriptneko.game_assets import raster
from scriptneko.sdk import GameAssetError, RasterImageCodec, decode_png_rgba, encode_rgba_png


def webp(pixels, width=9, height=7, *, lossless=True):
    output = BytesIO()
    with Image.frombytes("RGBA", (width, height), pixels) as image:
        image.save(output, format="WEBP", lossless=lossless, exact=True, quality=85)
    return output.getvalue()


def riff_chunk(kind, payload):
    return kind + struct.pack("<I", len(payload)) + payload + (b"\0" if len(payload) & 1 else b"")


def png_chunk(kind, payload):
    return (struct.pack(">I", len(payload)) + kind + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))


def with_metadata(raw):
    native = raster._webp_chunks(raw)
    flags = 0x20 | 0x08 | 0x04 | (0x10 if native.alpha else 0)
    header = bytes([flags]) + b"\0" * 3 + (native.width - 1).to_bytes(3, "little") + (native.height - 1).to_bytes(3, "little")
    body = (riff_chunk(b"VP8X", header) + riff_chunk(b"ICCP", b"opaque color profile")
            + b"".join(encoded for _, _, encoded in native.chunks)
            + riff_chunk(b"EXIF", b"original exif") + riff_chunk(b"XMP ", b"original xmp")
            + riff_chunk(b"cust", b"native opaque metadata\xff"))
    return b"RIFF" + struct.pack("<I", len(body) + 4) + b"WEBP" + body + b"native trailer"


class PngChunkBudgetTests(unittest.TestCase):
    def test_many_native_idat_chunks_remain_bounded_and_decodable(self):
        header = png_chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 6, 0, 0, 0))
        pixels = png_chunk(b'IDAT', zlib.compress(b'\0\x01\x02\x03\xff'))
        empty = png_chunk(b'IDAT', b'')
        raw = raster.PNG_SIGNATURE + header + empty * 5000 + pixels + png_chunk(b'IEND', b'')
        self.assertEqual(decode_png_rgba(raw), (1, 1, b'\x01\x02\x03\xff'))
        oversized = (raster.PNG_SIGNATURE + header + empty * raster.MAX_PNG_CHUNKS
                     + pixels + png_chunk(b'IEND', b''))
        with self.assertRaises(GameAssetError):
            decode_png_rgba(oversized)


def bmp(rows=None, *, width=3, bits=24, dib=40, top_down=False, masks=None, palette=()):
    """Independent Windows BMP writer; rows are top-down native pixel bytes."""
    if rows is None:
        rows = [b"\x1e\x14\x0a" * width, b"\x3c\x32\x28" * width]
    height = len(rows)
    header = bytearray(dib)
    compression = 3 if masks is not None else 0
    stride = ((width * bits + 31) // 32) * 4
    struct.pack_into("<IiiHHIIiiII", header, 0, dib, width, -height if top_down else height,
                     1, bits, compression, stride * height, 1234, 5678, len(palette), 0)
    extra_masks = b""
    if masks is not None:
        if dib == 40:
            extra_masks = struct.pack("<III", *masks[:3])
        else:
            struct.pack_into("<" + "I" * (4 if dib >= 56 else 3), header, 40,
                             *masks[:4 if dib >= 56 else 3])
    palette_bytes = b"".join(bytes((b, g, r, 0x91)) for r, g, b in palette)
    prefix = bytes(header) + extra_masks + palette_bytes + b"opaque pre-pixel gap"
    offset = 14 + len(prefix)
    payload = b"".join(row + bytes((0xD0 + i) % 256 for i in range(stride - len(row)))
                       for row in (rows if top_down else reversed(rows)))
    profile = b""
    if dib == 124:
        profile = b"opaque embedded ICC profile"
        header = bytearray(prefix)
        struct.pack_into("<III", header, 108, 0, offset + len(payload) - 14, len(profile))
        prefix = bytes(header)
    size = offset + len(payload) + len(profile)
    return (b"BM" + struct.pack("<IHHI", size, 0x1234, 0x5678, offset)
            + prefix + payload + profile + b"native post-file trailer\0")


class PublicRasterTests(unittest.TestCase):
    def setUp(self):
        self.codec = RasterImageCodec("example:raster")
        self.pixels = bytes((20, 40, 60, 128)) * 63

    def test_public_exports_and_namespaced_identity(self):
        self.assertIs(sdk.RasterImageCodec, RasterImageCodec)
        self.assertIs(sdk.decode_png_rgba, decode_png_rgba)
        self.assertIs(sdk.encode_rgba_png, encode_rgba_png)
        self.assertEqual(sdk.SDK_VERSION, "2.27.0")
        for identity, version in (("not namespaced", "1.0.0"), (None, "1.0.0"), ("example:image", "bad")):
            with self.assertRaises(GameAssetError):
                RasterImageCodec(identity, version)
        self.assertFalse(hasattr(sdk, "png_pixels"))
        self.assertFalse(hasattr(sdk, "rgba_png"))

    def test_webp_capability_is_admitted_before_byte_decode(self):
        raw = webp(self.pixels)
        document = self.codec.decode(raw, {"format": "webp"})
        with patch.object(raster.features, "check", return_value=False), \
                patch.object(Image, "open", side_effect=AssertionError("missing decoder reached image data")):
            for operation in (lambda: self.codec.validate_config({"format": "webp"}),
                              lambda: self.codec.decode(raw, {"format": "webp"}),
                              lambda: self.codec.encode(document, {}, {"format": "webp"})):
                with self.assertRaises(GameAssetError) as error:
                    operation()
                self.assertEqual(error.exception.code, "dependency")
            self.codec.validate_config({"format": "png"})

    def test_canonical_png_helpers_retain_exact_rgba(self):
        raw = encode_rgba_png(9, 7, self.pixels)
        self.assertEqual(decode_png_rgba(raw), (9, 7, self.pixels))
        for width, height, pixels in ((True, 1, b"\0" * 4), (1.5, 1, b"\0" * 4),
                                      (1, 1, bytearray(4)), (1, 1, b""), (8192, 8192, b"")):
            with self.assertRaises(GameAssetError):
                encode_rgba_png(width, height, pixels)
        with self.assertRaises(GameAssetError):
            decode_png_rgba(raw, atlas="guess")

    def test_snapshot_is_bound_to_codec_identity_version_and_configuration(self):
        raw = encode_rgba_png(9, 7, self.pixels)
        document = self.codec.decode(raw, {"format": "png"})
        for codec in (RasterImageCodec("other:raster"), RasterImageCodec("example:raster", "2.0.0")):
            altered = replace(document, codec_id=codec.codec_id)
            with self.assertRaises(GameAssetError):
                codec.encode(altered, {}, {"format": "png"})
        with self.assertRaises(GameAssetError):
            self.codec.encode(document, {}, {"format": "webp"})

    def test_malformed_png_metadata_after_idat_remains_a_domain_error(self):
        raw = encode_rgba_png(2, 2, bytes((1, 2, 3, 4)) * 4)
        for kind, payload in ((b"iCCP", b""), (b"iCCP", b"x\0\1invalid"),
                              (b"zTXt", b"x\0\1invalid"), (b"zTXt", b"x\0\0invalid")):
            malformed = raw[:-12] + png_chunk(kind, payload) + raw[-12:]
            with self.subTest(kind=kind, payload=payload):
                with self.assertRaises(GameAssetError):
                    decode_png_rgba(malformed)
                with self.assertRaises(GameAssetError):
                    self.codec.decode(malformed, {"format": "png"})

    def test_decoder_boundary_maps_pillow_data_errors_to_domain_errors(self):
        raw = encode_rgba_png(2, 2, bytes((1, 2, 3, 4)) * 4)
        for error in (IndexError("bad ancillary payload"), SyntaxError("bad compressed metadata"),
                      struct.error("short field"), zlib.error("invalid compressed bytes")):
            with self.subTest(error=type(error).__name__), patch.object(Image, "open", side_effect=error):
                with self.assertRaises(GameAssetError):
                    decode_png_rgba(raw)
                with self.assertRaises(GameAssetError):
                    self.codec.decode(raw, {"format": "png"})

    def test_compressed_png_metadata_limits_apply_before_pillow_allocation(self):
        raw = encode_rgba_png(2, 2, bytes((1, 2, 3, 4)) * 4)
        compressed = zlib.compress(b"x" * (raster.MAX_COMPRESSED_METADATA_BYTES + 1))
        oversized = raw[:-12] + png_chunk(b"zTXt", b"Comment\0\0" + compressed) + raw[-12:]
        with patch.object(Image, "open", side_effect=AssertionError("metadata reached Pillow before admission")):
            with self.assertRaises(GameAssetError) as error:
                self.codec.decode(oversized, {"format": "png"})
        self.assertEqual(error.exception.code, "limit")
        text = png_chunk(b"zTXt", b"Comment\0\0" + zlib.compress(b"1234567890"))
        aggregate = raw[:-12] + text + text + raw[-12:]
        with patch.object(raster, "MAX_METADATA_BYTES", 16):
            with self.assertRaises(GameAssetError) as error:
                decode_png_rgba(aggregate)
        self.assertEqual(error.exception.code, "limit")

    def test_valid_compressed_png_metadata_after_idat_survives_native_edit(self):
        raw = encode_rgba_png(2, 2, bytes((1, 2, 3, 4)) * 4)
        text = png_chunk(b"zTXt", b"Comment\0\0" + zlib.compress(b"native localization note"))
        native = raw[:-12] + text + raw[-12:]
        document = self.codec.decode(native, {"format": "png"})
        target = bytes((241, 11, 12, 0)) * 4
        output = self.codec.encode(document, {"0": encode_rgba_png(2, 2, target)}, {"format": "png"})
        self.assertIn(text, output)
        self.assertEqual(decode_png_rgba(output)[2], target)

    def test_lossless_webp_noop_and_transparent_rgb_edits_are_exact(self):
        raw = webp(self.pixels)
        document = self.codec.decode(raw, {"format": "webp"})
        self.assertEqual(self.codec.encode(document, {"0": document.frames[0].png}, {"format": "webp"}), raw)
        pixels = bytes((251, 17, 129, 0)) + self.pixels[4:]
        output = self.codec.encode(document, {"0": encode_rgba_png(9, 7, pixels)}, {"format": "webp"})
        self.assertEqual(raster._webp_chunks(output).subtype, b"VP8L")
        restored = self.codec.decode(output, {"format": "webp"})
        self.assertEqual(decode_png_rgba(restored.frames[0].png)[2], pixels)

    def test_lossy_webp_noop_is_exact_and_edits_explicitly_use_lossless_webp(self):
        opaque = bytes((20, 40, 60, 255)) * 63
        raw = webp(opaque, lossless=False)
        self.assertEqual(raster._webp_chunks(raw).subtype, b"VP8 ")
        document = self.codec.decode(raw, {"format": "webp"})
        self.assertEqual(self.codec.encode(document, {}, {"format": "webp"}), raw)
        target = bytes((230, 0, 50, 255)) + decode_png_rgba(document.frames[0].png)[2][4:]
        output = self.codec.encode(document, {"0": encode_rgba_png(9, 7, target)}, {"format": "webp"})
        self.assertTrue(output.startswith(b"RIFF"))
        self.assertEqual(raster._webp_chunks(output).subtype, b"VP8L")
        self.assertEqual(decode_png_rgba(self.codec.decode(output, {"format": "webp"}).frames[0].png)[2], target)

    def test_webp_preserves_metadata_unknown_chunks_order_and_trailer(self):
        raw = with_metadata(webp(self.pixels))
        document = self.codec.decode(raw, {"format": "webp"})
        self.assertEqual(self.codec.encode(document, {"0": document.frames[0].png}, {"format": "webp"}), raw)
        target = bytes((120, 0, 50, 0)) + self.pixels[4:]
        output = self.codec.encode(document, {"0": encode_rgba_png(9, 7, target)}, {"format": "webp"})
        before, after = raster._webp_chunks(raw), raster._webp_chunks(output)
        metadata_before = [(kind, encoded) for kind, _, encoded in before.chunks if kind not in (b"VP8X", b"VP8L")]
        metadata_after = [(kind, encoded) for kind, _, encoded in after.chunks if kind not in (b"VP8X", b"VP8L")]
        self.assertEqual(metadata_before, metadata_after)
        self.assertEqual(before.trailer, after.trailer)
        self.assertEqual(after.chunks[0][1], before.chunks[0][1])

    def test_webp_atlas_tiles_reconstruct_one_native_canvas(self):
        raw = with_metadata(webp(self.pixels))
        with patch.object(raster, "MAX_SINGLE_VIEW_PIXELS", 32), patch.object(raster, "TILE_EDGE", 4):
            document = self.codec.decode(raw, {"format": "webp"})
            self.assertEqual(len(document.frames), 6)
            tile = document.frames[-1]
            target = bytes((9, 8, 7, 0)) * (tile.width * tile.height)
            output = self.codec.encode(document, {tile.frame_id: encode_rgba_png(tile.width, tile.height, target)}, {"format": "webp"})
            restored = self.codec.decode(output, {"format": "webp"})
            for before, after in zip(document.frames, restored.frames):
                self.assertEqual(before.state, after.state)
                expected = target if before.frame_id == tile.frame_id else decode_png_rgba(before.png)[2]
                self.assertEqual(decode_png_rgba(after.png)[2], expected)

    def test_webp_riff_sizes_padding_and_duplicate_image_fail(self):
        raw = webp(self.pixels)
        bad_size = raw[:4] + struct.pack("<I", len(raw) + 100) + raw[8:]
        odd_size = raw[:4] + struct.pack("<I", len(raw) - 9) + raw[8:]
        body = raw[12:] + raw[12:]
        duplicate = b"RIFF" + struct.pack("<I", len(body) + 4) + b"WEBP" + body
        unknown = riff_chunk(b"cust", b"x")[:-1] + b"\xff"
        bad_padding = b"RIFF" + struct.pack("<I", len(raw) - 8 + len(unknown)) + raw[8:] + unknown
        for value in (raw[:-1], bad_size, odd_size, duplicate, bad_padding):
            with self.subTest(length=len(value)), self.assertRaises(GameAssetError):
                self.codec.decode(value, {"format": "webp"})

    def test_webp_animation_and_invalid_feature_order_fail(self):
        raw = with_metadata(webp(self.pixels))
        header = raster._webp_chunks(raw).chunks[0][2]
        animation = b"RIFF" + struct.pack("<I", 4 + len(header) + 8) + b"WEBP" + header + riff_chunk(b"ANIM", b"")
        native = raster._webp_chunks(raw)
        chunks = [encoded for _, _, encoded in native.chunks]
        chunks[1], chunks[2] = chunks[2], chunks[1]
        body = b"".join(chunks)
        wrong_order = b"RIFF" + struct.pack("<I", 4 + len(body)) + b"WEBP" + body
        for value in (animation, wrong_order):
            with self.assertRaises(GameAssetError):
                self.codec.decode(value, {"format": "webp"})

    def test_webp_geometry_admission_precedes_pillow_decode(self):
        raw = bytearray(webp(self.pixels))
        # VP8L geometry 16384x16384 exceeds the document's 64M-pixel budget.
        struct.pack_into("<I", raw, 21, 0x0FFFFFFF)
        with patch.object(Image, "open", side_effect=AssertionError("Pillow reached before geometry checks")):
            with self.assertRaises(GameAssetError) as error:
                self.codec.decode(bytes(raw), {"format": "webp"})
        self.assertEqual(error.exception.code, "limit")

    def test_bmp_24bit_windows_headers_row_orientation_and_exact_noop(self):
        for dib in (40, 52, 56, 108, 124):
            for top_down in (False, True):
                with self.subTest(dib=dib, top_down=top_down):
                    raw = bmp(dib=dib, top_down=top_down)
                    document = self.codec.decode(raw, {"format": "bmp"})
                    self.assertEqual(decode_png_rgba(document.frames[0].png),
                                     (3, 2, bytes((10, 20, 30, 255)) * 3 + bytes((40, 50, 60, 255)) * 3))
                    self.assertEqual(self.codec.encode(document, {}, {"format": "bmp"}), raw)
                    self.assertEqual(self.codec.encode(document, {"0": document.frames[0].png}, {"format": "bmp"}), raw)

    def test_bmp_core_24bit_roundtrip_preserves_header_padding_and_trailer(self):
        # Independently formed BITMAPCOREHEADER, bottom-up rows and odd stride.
        width, height = 3, 2
        offset, stride = 29, 12
        pixels = (b"\x3c\x32\x28" * width + b"\xd1\xd2\xd3"
                  + b"\x1e\x14\x0a" * width + b"\xe1\xe2\xe3")
        header = (b"BM" + struct.pack("<IHHI", offset + len(pixels), 17, 19, offset)
                  + struct.pack("<IHHHH", 12, width, height, 1, 24) + b"gap")
        raw = header + pixels + b"opaque trailer"
        document = self.codec.decode(raw, {"format": "bmp"})
        self.assertEqual(decode_png_rgba(document.frames[0].png)[2],
                         bytes((10, 20, 30, 255)) * width + bytes((40, 50, 60, 255)) * width)
        self.assertEqual(self.codec.encode(document, {}, {"format": "bmp"}), raw)
        target = bytes((1, 2, 3, 255)) + decode_png_rgba(document.frames[0].png)[2][4:]
        output = self.codec.encode(document, {"0": encode_rgba_png(width, height, target)}, {"format": "bmp"})
        self.assertEqual(output[:offset], raw[:offset])
        self.assertEqual(output[offset + 9:offset + stride], raw[offset + 9:offset + stride])
        self.assertEqual(output[offset + stride + 9:], raw[offset + stride + 9:])
        self.assertEqual(decode_png_rgba(self.codec.decode(output, {"format": "bmp"}).frames[0].png)[2], target)
        with self.assertRaises(GameAssetError):
            self.codec.encode(document, {"0": encode_rgba_png(width, height, bytes((1, 2, 3, 0)) * 6)}, {"format": "bmp"})

    def test_bmp_core_rejects_bad_layout_before_native_decoder(self):
        payload = b"\x01\x02\x03\x00"
        good = bytearray(b"BM" + struct.pack("<IHHI", 30, 0, 0, 26)
                         + struct.pack("<IHHHH", 12, 1, 1, 1, 24) + payload)
        malformed = []
        for at, fmt, value in ((10, "<I", 25), (2, "<I", 29), (18, "<H", 0),
                               (22, "<H", 2), (24, "<H", 8)):
            bad = bytearray(good); struct.pack_into(fmt, bad, at, value); malformed.append(bytes(bad))
        malformed.append(bytes(good[:-1]))
        with patch.object(Image, "open", side_effect=AssertionError("bad BMP reached Pillow")):
            for raw in malformed:
                with self.subTest(raw=raw), self.assertRaises(GameAssetError):
                    self.codec.decode(raw, {"format": "bmp"})

    def test_bmp_changed_pixels_preserve_headers_unknown_bytes_padding_profile_and_trailer(self):
        for top_down in (False, True):
            raw = bmp(dib=124, top_down=top_down)
            document = self.codec.decode(raw, {"format": "bmp"})
            target = bytes((1, 2, 3, 255)) + decode_png_rgba(document.frames[0].png)[2][4:]
            output = self.codec.encode(document, {"0": encode_rgba_png(3, 2, target)}, {"format": "bmp"})
            native = raster._bmp_header(raw)
            self.assertTrue(output.startswith(b"BM"))
            self.assertEqual(len(output), len(raw))
            self.assertEqual(output[:native.offset], raw[:native.offset])
            for y in range(2):
                start = native.offset + y * native.stride + 9
                self.assertEqual(output[start:start + 3], raw[start:start + 3])
            self.assertEqual(output[native.offset + native.stride * 2:], raw[native.offset + native.stride * 2:])
            self.assertEqual(decode_png_rgba(self.codec.decode(output, {"format": "bmp"}).frames[0].png)[2], target)

    def test_bmp_uncompressed_two_byte_terminator_is_preserved(self):
        for bits, row in ((24, b"\x03\x02\x01" * 3), (32, b"\x03\x02\x01\xa9" * 3)):
            original = bmp([row], bits=bits)
            native = raster._bmp_header(original)
            end = native.offset + native.stride * native.height
            raw = bytearray(original[:end] + b"\0\0")
            struct.pack_into("<I", raw, 2, len(raw))
            struct.pack_into("<I", raw, 34, native.stride * native.height + 2)
            raw = bytes(raw)
            with self.subTest(bits=bits):
                document = self.codec.decode(raw, {"format": "bmp"})
                self.assertEqual(self.codec.encode(document, {}, {"format": "bmp"}), raw)
                rgba = bytes((7, 8, 9, 255)) * 3
                result = self.codec.encode(document, {"0": encode_rgba_png(3, 1, rgba)}, {"format": "bmp"})
                self.assertEqual(result[:native.offset], raw[:native.offset])
                self.assertEqual(result[end:], b"\0\0")
                self.assertEqual(decode_png_rgba(self.codec.decode(result, {"format": "bmp"}).frames[0].png)[2], rgba)
                for invalid in (raw[:-1] + b"\x01", raw[:-1]):
                    with self.assertRaises(GameAssetError):
                        self.codec.decode(invalid, {"format": "bmp"})

    def test_bmp_32bit_reserved_byte_and_explicit_alpha_bitfields_are_distinct(self):
        raw = bmp([b"\x03\x02\x01\xA9" * 3], bits=32)
        document = self.codec.decode(raw, {"format": "bmp"})
        self.assertEqual(decode_png_rgba(document.frames[0].png)[2], bytes((1, 2, 3, 255)) * 3)
        target = bytes((7, 8, 9, 255)) * 3
        output = self.codec.encode(document, {"0": encode_rgba_png(3, 1, target)}, {"format": "bmp"})
        offset = raster._bmp_header(raw).offset
        self.assertEqual(output[offset:offset + 12], b"\x09\x08\x07\xA9" * 3)
        with self.assertRaises(GameAssetError) as error:
            self.codec.encode(document, {"0": encode_rgba_png(3, 1, bytes((7, 8, 9, 0)) * 3)}, {"format": "bmp"})
        self.assertEqual(error.exception.code, "nonrepresentable")
        for masks in ((0xFF0000, 0xFF00, 0xFF, 0xFF000000),
                      (0xFF, 0xFF00, 0xFF0000, 0xFF000000)):
            raw = bmp([b"\x03\x02\x01\xA9" * 3], bits=32, dib=108, masks=masks)
            document = self.codec.decode(raw, {"format": "bmp"})
            target = bytes((221, 111, 77, 0)) * 3
            output = self.codec.encode(document, {"0": encode_rgba_png(3, 1, target)}, {"format": "bmp"})
            self.assertEqual(output[:offset], raw[:offset])
            self.assertEqual(decode_png_rgba(self.codec.decode(output, {"format": "bmp"}).frames[0].png)[2], target)

    def test_bmp_16bit_masks_allow_only_exactly_representable_edits(self):
        for masks in (None, (0x7C00, 0x3E0, 0x1F, 0), (0xF800, 0x7E0, 0x1F, 0)):
            raw = bmp([b"\0\x80" * 3], bits=16, masks=masks)
            document = self.codec.decode(raw, {"format": "bmp"})
            target = bytes((255, 0, 255, 255)) * 3
            output = self.codec.encode(document, {"0": encode_rgba_png(3, 1, target)}, {"format": "bmp"})
            self.assertEqual(decode_png_rgba(self.codec.decode(output, {"format": "bmp"}).frames[0].png)[2], target)
            if masks is None or masks[0] == 0x7C00:
                offset = raster._bmp_header(raw).offset
                self.assertTrue(all(output[offset + x * 2 + 1] & 0x80 for x in range(3)))
            with self.assertRaises(GameAssetError) as error:
                self.codec.encode(document, {"0": encode_rgba_png(3, 1, bytes((1, 2, 3, 255)) * 3)}, {"format": "bmp"})
            self.assertEqual(error.exception.code, "nonrepresentable")

    def test_bmp_palette_indices_padding_and_duplicate_colors_are_preserved(self):
        for bits, width, row in ((1, 5, b"\xAF"), (4, 3, b"\x12\x3A"), (8, 3, b"\x01\x02\x03")):
            palette = ((0, 0, 0), (255, 255, 255)) if bits == 1 else (
                (0, 0, 0), (255, 0, 0), (255, 0, 0), (0, 0, 255))
            raw = bmp([row], bits=bits, width=width, palette=palette)
            document = self.codec.decode(raw, {"format": "bmp"})
            original = decode_png_rgba(document.frames[0].png)[2]
            target = bytes((*palette[0], 255)) + original[4:]
            output = self.codec.encode(document, {"0": encode_rgba_png(width, 1, target)}, {"format": "bmp"})
            native = raster._bmp_header(raw)
            self.assertEqual(output[:native.offset], raw[:native.offset])
            self.assertEqual(decode_png_rgba(self.codec.decode(output, {"format": "bmp"}).frames[0].png)[2], target)
            if bits == 4:
                self.assertEqual(output[native.offset + 1], 0x3A)
                self.assertEqual(output[native.offset] & 0x0F, 2)
            if bits == 1:
                self.assertEqual(output[native.offset] & 7, row[0] & 7)
            with self.assertRaises(GameAssetError) as error:
                self.codec.encode(document, {"0": encode_rgba_png(width, 1, bytes((17, 33, 77, 255)) * width)}, {"format": "bmp"})
            self.assertEqual(error.exception.code, "nonrepresentable")

    def test_bmp_small_grayscale_palette_does_not_change_declared_index_bit_depth(self):
        for bits, row in ((4, b"\x01\x10"), (8, b"\0\1\1\0")):
            raw = bmp([row], width=4, bits=bits, palette=((0, 0, 0), (255, 255, 255)))
            document = self.codec.decode(raw, {"format": "bmp"})
            expected = bytes((0, 0, 0, 255)) + bytes((255, 255, 255, 255)) * 2 + bytes((0, 0, 0, 255))
            self.assertEqual(decode_png_rgba(document.frames[0].png)[2], expected)
            target = bytes((255, 255, 255, 255)) * 4
            output = self.codec.encode(document, {"0": encode_rgba_png(4, 1, target)}, {"format": "bmp"})
            self.assertEqual(decode_png_rgba(self.codec.decode(output, {"format": "bmp"}).frames[0].png)[2], target)

    def test_bmp_geometry_and_encoding_bounds_precede_native_decoder(self):
        raw = bmp()
        cases = []
        for at, fmt, value in ((14, "I", 12), (18, "i", -1), (22, "i", 0), (18, "i", 64_000_001),
                               (26, "H", 2), (28, "H", 2), (30, "I", 1), (10, "I", 20),
                               (2, "I", len(raw) + 1), (34, "I", 1)):
            changed = bytearray(raw)
            struct.pack_into("<" + fmt, changed, at, value)
            cases.append(bytes(changed))
        cases.extend((raw[:53], raw[:-30], b"ZZ" + raw[2:]))
        with patch.object(Image, "open", side_effect=AssertionError("malformed BMP reached Pillow")):
            for malformed in cases:
                with self.subTest(header=malformed[:38]), self.assertRaises(GameAssetError):
                    self.codec.decode(malformed, {"format": "bmp"})

    def test_bmp_rejects_invalid_masks_palettes_and_overlapping_color_profiles(self):
        invalid_masks = ((0xFF0000, 0xFF0000, 0xFF, 0), (0, 0xFF00, 0xFF, 0),
                         (0xFA0000, 0xFF00, 0xFF, 0), (1 << 32, 0xFF00, 0xFF, 0))
        for masks in invalid_masks[:-1]:
            with self.assertRaises(GameAssetError):
                self.codec.decode(bmp(bits=32, rows=[b"\0" * 12], dib=56, masks=masks), {"format": "bmp"})
        raw = bmp(rows=[b"\x03"], width=1, bits=8, palette=((0, 0, 0), (255, 255, 255)))
        with self.assertRaises(GameAssetError):
            self.codec.decode(raw, {"format": "bmp"})
        raw = bytearray(bmp(dib=124))
        struct.pack_into("<I", raw, 14 + 112, raster._bmp_header(bytes(raw)).offset - 14)
        with self.assertRaises(GameAssetError):
            self.codec.decode(bytes(raw), {"format": "bmp"})

    def test_bmp_atlas_views_reconstruct_native_canvas_without_flattening(self):
        raw = bmp([b"\x1e\x14\x0a" * 9 for _ in range(7)], width=9)
        with patch.object(raster, "MAX_SINGLE_VIEW_PIXELS", 32), patch.object(raster, "TILE_EDGE", 4):
            document = self.codec.decode(raw, {"format": "bmp"})
            self.assertEqual(len(document.frames), 6)
            tile = document.frames[-1]
            target = bytes((9, 8, 7, 255)) * tile.width * tile.height
            output = self.codec.encode(document, {tile.frame_id: encode_rgba_png(tile.width, tile.height, target)}, {"format": "bmp"})
            restored = self.codec.decode(output, {"format": "bmp"})
            for before, after in zip(document.frames, restored.frames):
                expected = target if before.frame_id == tile.frame_id else decode_png_rgba(before.png)[2]
                self.assertEqual(before.state, after.state)
                self.assertEqual(decode_png_rgba(after.png)[2], expected)


if __name__ == "__main__":
    unittest.main()
