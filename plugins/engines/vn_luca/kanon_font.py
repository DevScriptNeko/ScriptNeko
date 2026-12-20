# SPDX-License-Identifier: GPL-3.0-only
"""Independent bounded CZ2 indexed font atlas variant; native header frozen.

Facts only: G2-Games/lbee-utils 69a238702a83690a4da53fb8611206b496fdd150
cz2/compression/binio metadata (GPL-3.0). No upstream implementation copied.
"""

from struct import pack, unpack_from, iter_unpack

from .cz import CzImageCodec, _Native, MAX_BYTES, MAX_PIXELS, fail

VARIANT = "kanon-cz2-indexed8-frozen-header-v1"


class KanonFontImage(CzImageCodec):
    codec_id = "vn_luca:kanon-cz2-font"

    @staticmethod
    def variant(config):
        from collections.abc import Mapping

        if not isinstance(config, Mapping) or dict(config) != {"variant": VARIANT}:
            fail("config", "Select the exact indexed Kanon CZ2 font atlas variant")
        return VARIANT

    def _expand2(self, body, expected):
        if len(body) < 12:
            fail("compression", "CZ2 directory is truncated")
        (count,) = unpack_from("<I", body)
        if not 1 <= count <= 4096 or 4 + count * 8 > len(body):
            fail("compression", "CZ2 directory exceeds its bounded chunk count")
        rows = tuple(iter_unpack("<II", body[4 : 4 + count * 8]))
        if (
            sum(a for a, b in rows) + 4 + count * 8 != len(body)
            or sum(b for a, b in rows) != expected
            or any(a < 2 or b < 1 for a, b in rows)
        ):
            fail("compression", "CZ2 extents differ from their native pixel count")
        output, cursor = bytearray(), 4 + count * 8
        for stored, size in rows:
            self.check()
            packed = body[cursor : cursor + stored]
            cursor += stored
            # The independent writer emits ordinary short literal tokens. This
            # shortcut validates that exact native grammar before avoiding a
            # dictionary whose entries no token would ever reference.
            if stored == size * 2 and size <= 262144 - 256:
                low, high = packed[0::2], packed[1::2]
                if not any(v & 1 for v in low) and not any(v > 1 for v in high):
                    output.extend((a >> 1) | (b << 7) for a, b in zip(low, high))
                    continue
            start, end = len(output), len(output) + size
            spans, previous, bit = [], None, 0
            while len(output) < end:
                if len(spans) % 8192 == 0:
                    self.check()
                flag = (packed[bit // 8] >> (bit % 8)) & 1 if bit < stored * 8 else 0
                width = 19 if flag else 16
                if bit + width > stored * 8:
                    fail("compression", "CZ2 compressed token is truncated")
                word = int.from_bytes(
                    packed[bit // 8 : (bit + width + 7) // 8], "little"
                ) >> (bit % 8)
                code = (word >> 1) & ((1 << (width - 1)) - 1)
                bit += width
                at = len(output)
                if code < 256:
                    output.append(code)
                elif 257 <= code < 257 + len(spans):
                    offset, length = spans[code - 257]
                    output.extend(output[offset : offset + length])
                elif code == 257 + len(spans) and previous is not None:
                    offset, length = previous
                    output.extend(output[offset : offset + length])
                    output.append(output[offset])
                else:
                    fail("compression", "CZ2 dictionary token has no qualified prefix")
                length = len(output) - at
                if len(output) > end:
                    fail("compression", "CZ2 token crosses its declared chunk extent")
                if previous is not None:
                    if len(spans) >= 262144 - 257:
                        fail("limit", "CZ2 dictionary exceeds its 18-bit native limit")
                    spans.append((previous[0], previous[1] + 1))
                previous = (at, length)
            if not 0 <= stored * 8 - bit < 8 or int.from_bytes(
                packed[bit // 8 :], "little"
            ) >> (bit % 8):
                fail("compression", "CZ2 chunk contains extra non-padding tokens")
            assert len(output) - start == size
        return bytes(output)

    def _parse(self, raw, variant):
        if (
            type(raw) is not bytes
            or not 1042 + 12 <= len(raw) <= MAX_BYTES
            or raw[:4] != b"CZ2\0"
        ):
            fail("variant", "CZ2 font requires bounded native indexed bytes")
        header, width, height, depth = unpack_from("<IHHH", raw, 4)
        if (
            header != 18
            or depth != 8
            or not width
            or not height
            or width * height > MAX_PIXELS
        ):
            fail("variant", "CZ2 font atlas header or depth is unqualified")
        palette = raw[18:1042]
        if any(len(set(palette[component::4])) != 1 for component in range(3)):
            fail('variant', 'Kanon font atlas requires its native constant-RGB alpha palette')
        indices = self._expand2(raw[1042:], width * height)
        rgba = bytearray(width * height * 4)
        for component in range(4):
            rgba[component::4] = indices.translate(palette[component::4])
        return _Native(2, width, height, 8, 8, raw[:18], palette, bytes(rgba))

    def _indexed(self, rgba, palette, *, preserve_palette=False):
        # All 143 inspected atlases encode glyph coverage through alpha. Keep
        # their complete native palette and translate alpha in bounded C loops.
        return super()._indexed(rgba, palette, preserve_palette=True)

    def _pack(self, pixels):
        chunks = [pixels[i : i + 60000] for i in range(0, len(pixels), 60000)]
        directory = pack("<I", len(chunks)) + b"".join(
            pack("<II", len(c) * 2, len(c)) for c in chunks
        )
        body = bytearray(len(pixels) * 2)
        body[0::2] = bytes((v << 1) & 255 for v in pixels)
        body[1::2] = bytes(v >> 7 for v in pixels)
        return directory + body

    def _pack_compact(self, pixels, budget):
        output = self._pack(pixels)
        if len(output) > budget:
            fail("limit", "CZ2 literal atlas exceeds its bounded native output")
        return output
