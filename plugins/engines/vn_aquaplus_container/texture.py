"""Own Steam Texture/RGBA and byte-LZSS codec, from reviewed field facts only.

Primary facts: AquaPlusEditor TEX.cs at ce068288217e287da62d7e6a38300a56b290b238.
No license was established for that implementation; no code is incorporated.
See SIGLUS_AQUAPLUS_SOURCE_FACTS.md. This file and its fixtures are original.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import struct

from scriptneko.sdk import (GameAssetError, ImageDocument, ImageFrame,
                            decode_png_rgba, encode_rgba_png)

VARIANT = 'steam-texture-rgba-lzss-v1'
FIXED_VARIANT = 'steam-texture-rgba-fixed-tokens-v1'
SIGNATURE = b'Texture     '
RGBA_FORMAT = bytes.fromhex('0040000000001008')
MAX_BYTES = 128 * 1024**2
MAX_PIXELS = 16000000
CHUNK = 65536


def _fail(code, message):
    raise GameAssetError(code, message)


@dataclass(frozen=True)
class _Native:
    width: int
    height: int
    rgba: bytes
    section_end: int
    aligned_end: int
    changed_safe: bool
    fixed_safe: bool


def _parts_tail(width, height):
    """The individually qualified, exact metadata shape; no guessed fields."""
    return (b'Parts       ' + struct.pack('<II8f', 52, 1, 0, 0, width, height, 0, 0, 1, 1)
            + bytes(4) + b'Anime       ' + struct.pack('<II', 20, 0) + bytes(12))


@dataclass(frozen=True)
class _Snapshot:
    variant: str
    raw_digest: bytes
    png_digest: bytes
    width: int
    height: int


class SteamTextureCodec:
    api_version = 1
    codec_id = 'vn_aquaplus_container:tex'
    version = '1.0.0'
    can_write = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def _check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant'}
                or type(config['variant']) is not str or config['variant'] not in (VARIANT, FIXED_VARIANT)):
            _fail('config', 'Steam Texture requires its explicit RGBA/LZSS variant')

    def _expand(self, packed, expected):
        self._check()
        if len(packed) < 16 or packed[:4] != b'LZ77':
            _fail('compression', 'Steam Texture requires complete byte-LZSS framing')
        expanded, operations, data_at = struct.unpack_from('<III', packed, 4)
        flag_count = (operations + 7) // 8
        if expanded != expected or not 1 <= expected <= MAX_PIXELS * 4:
            _fail('bounds', 'Steam Texture expanded size does not match RGBA dimensions')
        if not (1 <= operations <= expected <= operations * 255):
            _fail('limit', 'Steam Texture operation count exceeds its output capacity')
        if (data_at != 16 + flag_count or data_at > len(packed)
                or not operations <= len(packed) - data_at <= operations * 2):
            _fail('bounds', 'Steam Texture flag and token extents disagree')
        result = bytearray(expected)
        cursor, written, remaining = data_at, 0, operations
        for flag_at in range(16, data_at):
            if not (flag_at - 16) % 4096:
                self._check()
            count = min(8, remaining)
            flag = packed[flag_at]
            if flag == 0:
                if cursor + count > len(packed) or written + count > expected:
                    _fail('truncated', 'Steam Texture literals exceed their declared extent')
                result[written:written + count] = packed[cursor:cursor + count]
                cursor += count
                written += count
            else:
                for bit in range(count):
                    if cursor >= len(packed):
                        _fail('truncated', 'Steam Texture token is truncated')
                    value = packed[cursor]
                    cursor += 1
                    if flag & (0x80 >> bit):
                        if cursor >= len(packed):
                            _fail('truncated', 'Steam Texture back-reference is truncated')
                        amount = packed[cursor] + 3
                        cursor += 1
                        # The source reader narrows this sum to a byte. Do not
                        # silently expand that grammar to lengths 256..258.
                        if amount > 255:
                            _fail('variant', 'Steam Texture long byte-wrapped reference is not qualified')
                        if not 1 <= value <= written or written + amount > expected:
                            _fail('compression', 'Steam Texture back-reference exceeds its output bounds')
                        period = result[written - value:written - value + min(value, amount)]
                        result[written:written + amount] = (period * ((amount + len(period) - 1) // len(period)))[:amount]
                        written += amount
                    else:
                        if written >= expected:
                            _fail('bounds', 'Steam Texture literal exceeds its expanded length')
                        result[written] = value
                        written += 1
            remaining -= count
        if remaining or cursor != len(packed) or written != expected:
            _fail('compression', 'Steam Texture output length, operations or trailing tokens disagree')
        self._check()
        return bytes(result)

    def _parse(self, raw):
        self._check()
        if type(raw) is not bytes or not 32 <= len(raw) <= MAX_BYTES:
            _fail('limit', 'Steam Texture native length exceeds its byte budget')
        if raw[:12] != SIGNATURE or raw[16:24] != RGBA_FORMAT:
            _fail('variant', 'Steam Texture signature or exact RGBA format descriptor is unsupported')
        section_end, stored, width, height = (struct.unpack_from('<I', raw, 12)[0],
                                              *struct.unpack_from('<IHH', raw, 24))
        if (not 1 <= width <= 8192 or not 1 <= height <= 8192
                or width * height > MAX_PIXELS):
            _fail('limit', 'Steam Texture dimensions exceed the single-frame budget')
        if section_end < 32 or section_end > len(raw) or stored != section_end - 32:
            _fail('bounds', 'Steam Texture section length and stored extent disagree')
        expected = width * height * 4
        packed = raw[32:section_end]
        if packed.startswith(b'LZ77'):
            rgba = self._expand(packed, expected)
        else:
            if len(packed) != expected:
                _fail('bounds', 'Steam Texture raw pixels must fill the exact RGBA canvas')
            rgba = packed
        aligned_end = (section_end + 7) & ~7
        # A following opaque section may contain physical offsets. Decode and
        # verbatim no-op are safe; do not relocate it during a changed export.
        changed_safe = (len(raw) == aligned_end and not any(raw[section_end:aligned_end]))
        fixed_safe = (not any(raw[section_end:aligned_end])
                      and raw[aligned_end:] == _parts_tail(width, height))
        return _Native(width, height, rgba, section_end, aligned_end, changed_safe, fixed_safe)

    def _document(self, raw, native, variant):
        self._check()
        png = encode_rgba_png(native.width, native.height, native.rgba)
        self._check()
        state = _Snapshot(variant, sha256(raw).digest(), sha256(png).digest(), native.width, native.height)
        return ImageDocument(self.codec_id, raw, (ImageFrame('canvas', png, native.width, native.height),), state)

    def decode(self, raw, config):
        self.validate_config(config)
        variant = config['variant']
        native = self._parse(raw)
        if variant == FIXED_VARIANT and not native.fixed_safe:
            _fail('variant', 'Fixed-token Steam Texture requires the exact qualified Parts/Anime tail')
        return self._document(raw, native, variant)

    def _checked(self, document, variant):
        # Capture immutable input bytes before cancellation or codec callbacks.
        raw = getattr(document, 'raw', None)
        if type(raw) is not bytes:
            _fail('snapshot', 'Steam Texture requires native immutable snapshot bytes')
        native = self._parse(raw)
        if variant == FIXED_VARIANT and not native.fixed_safe:
            _fail('variant', 'Fixed-token Steam Texture requires its qualified native tail')
        canonical = self._document(raw, native, variant)
        state = getattr(document, 'state', None)
        frames = getattr(document, 'frames', None)
        if (type(document) is not ImageDocument or type(document.api_version) is not int
                or document.api_version != 1 or type(document.codec_id) is not str
                or document.codec_id != self.codec_id or type(document.raw) is not bytes
                or document.raw != raw or type(state) is not _Snapshot
                or type(state.variant) is not str or type(state.raw_digest) is not bytes
                or type(state.png_digest) is not bytes or type(state.width) is not int
                or type(state.height) is not int or state != canonical.state
                or type(frames) is not tuple or len(frames) != 1):
            _fail('snapshot', 'Steam Texture document does not match its canonical native snapshot')
        frame = frames[0]
        expected = canonical.frames[0]
        if (type(frame) is not ImageFrame or type(frame.frame_id) is not str
                or type(frame.png) is not bytes or type(frame.width) is not int
                or type(frame.height) is not int or frame.state is not None
                or frame != expected):
            _fail('snapshot', 'Steam Texture frame differs from its canonical native canvas')
        return raw, native

    def _fixed(self, raw, native, rgba):
        """Change only literal values; prove every unchanged copy instruction."""
        output = bytearray(raw)
        if raw[32:36] != b'LZ77':
            for start in range(0, len(rgba), CHUNK):
                self._check()
                block = rgba[start:start + CHUNK]
                output[32 + start:32 + start + len(block)] = block
            return bytes(output)
        operations, data_at = struct.unpack_from('<II', raw, 40)
        cursor, written, remaining = 32 + data_at, 0, operations
        for flag_at in range(48, 32 + data_at):
            if not (flag_at - 48) % 4096:
                self._check()
            count = min(8, remaining)
            flags = raw[flag_at]
            if flags == 0:
                output[cursor:cursor + count] = rgba[written:written + count]
                cursor += count
                written += count
            else:
                for bit in range(count):
                    if flags & (0x80 >> bit):
                        distance, amount = raw[cursor], raw[cursor + 1] + 3
                        cursor += 2
                        if rgba[written:written + amount] != rgba[written - distance:written - distance + amount]:
                            _fail('representability', 'Steam Texture edit conflicts with a preserved LZSS back-reference')
                        written += amount
                    else:
                        output[cursor] = rgba[written]
                        cursor += 1
                        written += 1
            remaining -= count
        if cursor != native.section_end or written != len(rgba) or remaining:
            _fail('snapshot', 'Steam Texture fixed writer lost its validated instruction framing')
        self._check()
        return bytes(output)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        variant = config['variant']
        if not isinstance(replacements, Mapping):
            _fail('image', 'Steam Texture replacement mapping is invalid')
        selected = dict(replacements)
        if any(type(key) is not str or key != 'canvas' for key in selected):
            _fail('unknown_frame', 'Steam Texture replacement refers to an absent canvas')
        raw, native = self._checked(document, variant)
        if not selected:
            return raw
        target = selected['canvas']
        if type(target) is not bytes:
            _fail('image', 'Steam Texture replacement requires bounded PNG bytes')
        width, height, rgba = decode_png_rgba(target)
        self._check()
        if (width, height) != (native.width, native.height):
            _fail('dimensions', 'Steam Texture replacement must retain native dimensions')
        if rgba == native.rgba:
            return raw
        if variant == FIXED_VARIANT:
            result = self._fixed(raw, native, rgba)
            if len(result) != len(raw) or self._parse(result).rgba != rgba:
                _fail('verification', 'Steam Texture fixed-token export does not reproduce the requested RGBA')
            return result
        if not native.changed_safe:
            _fail('variant', 'Steam Texture changed export cannot relocate an opaque tail or padding')
        operations = len(rgba)
        flags_size = (operations + 7) // 8
        stored = 16 + flags_size + operations
        section_end = 32 + stored
        aligned_end = (section_end + 7) & ~7
        if aligned_end > MAX_BYTES:
            _fail('limit', 'Steam Texture literal export exceeds its native byte budget')
        header = bytearray(raw[:32])
        struct.pack_into('<I', header, 12, section_end)
        struct.pack_into('<I', header, 24, stored)
        # Independent writer: each operation is a literal, so all flags are 0.
        output = bytearray(header)
        output.extend(struct.pack('<4sIII', b'LZ77', operations, operations, 16 + flags_size))
        for remaining in range(flags_size, 0, -CHUNK):
            self._check()
            output.extend(b'\0' * min(CHUNK, remaining))
        for at in range(0, operations, CHUNK):
            self._check()
            output.extend(rgba[at:at + CHUNK])
        output.extend(b'\0' * (aligned_end - section_end))
        self._check()
        return bytes(output)
