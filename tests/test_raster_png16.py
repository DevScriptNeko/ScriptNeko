"""Independent native PNG16 fixtures and exact channel-level export evidence."""

from io import BytesIO
import struct
import unittest
from unittest.mock import patch
import zlib

from PIL import Image

from scriptneko.game_assets import raster
from scriptneko.sdk import (
    GameAssetError,
    RasterImageCodec,
    decode_png_rgba,
    encode_rgba_png,
)

CONFIG = {"format": "png"}
SIGNATURE = b"\x89PNG\r\n\x1a\n"
TRAILER = b"native-footer\0\xff"


def chunk(kind, payload):
    return (
        struct.pack(">I", len(payload))
        + kind
        + payload
        + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
    )


def fixture(
    width=3,
    height=5,
    color=6,
    *,
    values=None,
    transparency=None,
    stream=None,
    depth=16,
    interlace=0,
):
    channels = 3 if color == 2 else 4
    if values is None:
        values = [
            ((index * 3989 + 0x1234) & 65535)
            for index in range(width * height * channels)
        ]
        if color == 6:
            values[3] = 7  # Transparent in RGBA8; hidden RGB and alpha low bits matter.
    data = struct.pack(">" + "H" * len(values), *values)
    scan = bytearray()
    previous = bytes(width * channels * 2)
    bpp = channels * 2
    for y in range(height):
        row = data[y * len(previous) : (y + 1) * len(previous)]
        method = y % 5
        scan.append(method)
        for x, value in enumerate(row):
            a = row[x - bpp] if x >= bpp else 0
            b = previous[x]
            c = previous[x - bpp] if x >= bpp else 0
            p = a + b - c
            paeth = min((a, b, c), key=lambda candidate: abs(p - candidate))
            predictor = (0, a, b, (a + b) // 2, paeth)[method]
            scan.append((value - predictor) % 256)
        previous = row
    payload = zlib.compress(bytes(scan)) if stream is None else stream
    header = chunk(
        b"IHDR", struct.pack(">IIBBBBB", width, height, depth, color, 0, 0, interlace)
    )
    trns = b"" if transparency is None else chunk(b"tRNS", transparency)
    raw = (
        SIGNATURE
        + header
        + trns
        + chunk(b"tEXt", b"Author\0Generated fixture")
        + chunk(b"vpAg", b"safe unknown metadata")
        + chunk(b"vpAG", b"unsafe unknown metadata")
        + chunk(b"IDAT", payload[:3])
        + chunk(b"IDAT", payload[3:])
        + chunk(b"IEND", b"")
        + TRAILER
    )
    rgba = bytearray()
    for at in range(0, len(values), channels):
        pixel = values[at : at + channels]
        alpha = (
            pixel[3] >> 8
            if channels == 4
            else 0
            if transparency == struct.pack(">HHH", *pixel)
            else 255
        )
        rgba.extend((*(value >> 8 for value in pixel[:3]), alpha))
    return raw, tuple(values), bytes(rgba)


def native_samples(raw):
    """Independent emitted PNG parser: CRC, IHDR, filter-zero network samples."""
    at, compressed, kinds, key = 8, bytearray(), [], None
    while True:
        size, kind = struct.unpack_from(">I4s", raw, at)
        payload = raw[at + 8 : at + 8 + size]
        assert (
            struct.unpack_from(">I", raw, at + size + 8)[0]
            == zlib.crc32(kind + payload) & 0xFFFFFFFF
        )
        kinds.append(kind)
        at += size + 12
        if kind == b"IHDR":
            width, height, depth, color, compression, filtering, interlace = (
                struct.unpack(">IIBBBBB", payload)
            )
            assert (depth, compression, filtering, interlace) == (16, 0, 0, 0)
        elif kind == b"tRNS":
            key = payload
        elif kind == b"IDAT":
            compressed.extend(payload)
        elif kind == b"IEND":
            break
    channels = 3 if color == 2 else 4
    scan = zlib.decompress(compressed)
    stride = width * channels * 2
    assert len(scan) == (stride + 1) * height
    samples = []
    for y in range(height):
        assert scan[y * (stride + 1)] == 0
        row = scan[y * (stride + 1) + 1 : (y + 1) * (stride + 1)]
        samples.extend(struct.unpack(">" + "H" * (width * channels), row))
    return width, height, color, tuple(samples), key, kinds, raw[at:]


class RasterPng16Tests(unittest.TestCase):
    def setUp(self):
        self.codec = RasterImageCodec("fixture:png16")

    def test_all_five_filters_native_rgb_rgba_and_normal_rgba8_host_views(self):
        for color in (2, 6):
            raw, _samples, expected = fixture(color=color)
            self.assertEqual(decode_png_rgba(raw), (3, 5, expected))
            with Image.open(BytesIO(raw)) as independently_decoded:
                self.assertEqual(
                    independently_decoded.convert("RGBA").tobytes(), expected
                )
            document = self.codec.decode(raw, CONFIG)
            self.assertEqual(len(document.frames), 1)
            frame = document.frames[0]
            self.assertEqual(frame.png[24:26], b"\x08\x06")
            self.assertEqual(decode_png_rgba(frame.png), (3, 5, expected))
            self.assertEqual(self.codec.encode(document, {}, CONFIG), raw)
            same = encode_rgba_png(3, 5, expected)
            self.assertEqual(self.codec.encode(document, {"0": same}, CONFIG), raw)

    def test_changed_rgba16_preserves_every_untouched_low_bit_and_hidden_rgb(self):
        raw, samples, original_view = fixture()
        pixels = bytearray(original_view)
        pixels[0] = 172  # Change one hidden RGB channel under transparent alpha.
        pixels[7] = 99  # Change only another pixel's alpha channel.
        document = self.codec.decode(raw, CONFIG)
        out = self.codec.encode(
            document, {"0": encode_rgba_png(3, 5, bytes(pixels))}, CONFIG
        )
        width, height, color, after, key, kinds, trailer = native_samples(out)
        self.assertEqual((width, height, color, key, trailer), (3, 5, 6, None, TRAILER))
        expected = tuple(
            new * 257 if new != old else native
            for native, old, new in zip(samples, original_view, pixels)
        )
        self.assertEqual(after, expected)
        self.assertEqual(
            after[3], 7
        )  # Its RGBA8 value is zero, but native alpha was 7.
        self.assertIn(b"tEXt", kinds)
        self.assertIn(b"vpAg", kinds)
        self.assertNotIn(b"vpAG", kinds)
        self.assertEqual(decode_png_rgba(out)[2], bytes(pixels))

    def test_rgb16_transparency_compares_full_samples_and_survives_opaque_edit(self):
        key = struct.pack(">HHH", 0x1234, 0x5678, 0x9ABC)
        values = (0x1234, 0x5678, 0x9ABC, 0x1235, 0x5678, 0x9ABC)
        raw, samples, view = fixture(2, 1, 2, values=values, transparency=key)
        self.assertEqual(view[3::4], b"\0\xff")
        self.assertEqual(decode_png_rgba(raw)[2], view)
        pixels = bytearray(view)
        pixels[4] = 43
        document = self.codec.decode(raw, CONFIG)
        out = self.codec.encode(
            document, {"0": encode_rgba_png(2, 1, bytes(pixels))}, CONFIG
        )
        native = native_samples(out)
        self.assertEqual(native[2], 2)
        self.assertEqual(native[4], key)
        self.assertEqual(native[3], (*samples[:3], 43 * 257, *samples[4:]))
        self.assertEqual(decode_png_rgba(out)[2], bytes(pixels))

    def test_rgb16_promotes_alpha_and_trns_collisions_without_losing_rgb_bits(self):
        key = struct.pack(">HHH", 0x1111, 0x2222, 0x3333)
        values = (0x1111, 0x2222, 0x3333, 0x1213, 0x2324, 0x3435)
        raw, samples, view = fixture(2, 1, 2, values=values, transparency=key)
        cases = []
        alpha = bytearray(view)
        alpha[7] = 91
        cases.append(alpha)
        collision = bytearray(view)
        collision[4:7] = bytes((17, 34, 51))
        cases.append(collision)
        hidden = bytearray(view)
        hidden[0] = 44
        cases.append(hidden)
        for pixels in cases:
            with self.subTest(pixels=pixels):
                document = self.codec.decode(raw, CONFIG)
                out = self.codec.encode(
                    document, {"0": encode_rgba_png(2, 1, bytes(pixels))}, CONFIG
                )
                native = native_samples(out)
                self.assertEqual((native[2], native[4]), (6, None))
                expected = []
                for i in range(2):
                    expected.extend(
                        samples[i * 3 + c]
                        if pixels[i * 4 + c] == view[i * 4 + c]
                        else pixels[i * 4 + c] * 257
                        for c in range(3)
                    )
                    expected.append(pixels[i * 4 + 3] * 257)
                self.assertEqual(native[3], tuple(expected))
                self.assertEqual(decode_png_rgba(out)[2], bytes(pixels))

    def test_atlas_tile_edit_preserves_other_native_samples_and_geometry(self):
        raw, samples, view = fixture(6, 2, 6)
        pixels = bytearray(view)
        for y in range(2):
            for x in range(2, 4):
                pixels[(y * 6 + x) * 4] = 211
        tile = b"".join(
            bytes(pixels[(y * 6 + x) * 4 : (y * 6 + x) * 4 + 4])
            for y in range(2)
            for x in range(2, 4)
        )
        with (
            patch.object(raster, "MAX_SINGLE_VIEW_PIXELS", 3),
            patch.object(raster, "TILE_EDGE", 2),
        ):
            document = self.codec.decode(raw, CONFIG)
            self.assertEqual(
                [f.frame_id for f in document.frames],
                ["tile-0-0", "tile-0-1", "tile-0-2"],
            )
            out = self.codec.encode(
                document, {"tile-0-1": encode_rgba_png(2, 2, tile)}, CONFIG
            )
        after = native_samples(out)
        self.assertEqual(after[:3], (6, 2, 6))
        self.assertEqual(
            after[3],
            tuple(
                new * 257 if old != new else native
                for native, old, new in zip(samples, view, pixels)
            ),
        )

    def test_malformed_streams_variants_and_budgets_fail_before_pillow(self):
        cases = [
            fixture(stream=zlib.compress(b"\0" * 126) + zlib.compress(b"extra"))[0],
            fixture(stream=zlib.compress(b"\0" * 1000))[0],
            fixture(stream=b"bad")[0],
            fixture(stream=zlib.compress(b"\x05" + bytes(120)))[0],
            fixture(color=2, transparency=b"invalid")[0],
            fixture(transparency=bytes(6))[0],
            fixture(color=0)[0],
            fixture(color=4)[0],
            fixture(interlace=1)[0],
        ]
        with patch.object(
            Image, "open", side_effect=AssertionError("invalid PNG16 reached Pillow")
        ):
            for raw in cases:
                with self.subTest(size=len(raw)), self.assertRaises(GameAssetError):
                    self.codec.decode(raw, CONFIG)
            raw = fixture(2, 2, 6)[0]
            with (
                patch.object(raster, "MAX_VIEW_BYTES", 31),
                self.assertRaises(GameAssetError),
            ):
                self.codec.decode(raw, CONFIG)


if __name__ == "__main__":
    unittest.main()
