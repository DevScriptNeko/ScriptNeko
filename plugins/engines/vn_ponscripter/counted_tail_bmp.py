# SPDX-License-Identifier: GPL-3.0-only
"""Explicit BI_RGB24 variant whose image-size hint includes two opaque bytes.

Header/stride facts: Microsoft's BITMAPFILEHEADER/BITMAPINFOHEADER documentation.
No game implementation is included. The two bytes' function is not inferred.
"""
from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
import struct

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, RasterImageCodec

VARIANT = 'bmp-birgb24-counted-tail2-v1'
MAX_BYTES = 64 * 1024**2


def _fail(code, message):
    raise GameAssetError(code, message)


def _config(config):
    if not isinstance(config, Mapping):
        _fail('config', 'Select the explicit counted-tail BMP variant')
    seen = False
    for key in config:
        if seen or type(key) is not str or key != 'variant':
            _fail('config', 'Counted-tail BMP requires exactly one explicit variant')
        seen = True
        value = config[key]
        if type(value) is not str or value != VARIANT:
            _fail('config', 'Select the explicit counted-tail BMP variant')
    if not seen:
        _fail('config', 'Select the explicit counted-tail BMP variant')


def _normalized(raw):
    if type(raw) is not bytes or not 58 <= len(raw) <= MAX_BYTES or raw[:2] != b'BM':
        _fail('limit', 'Counted-tail BMP requires bounded native BM bytes')
    size, reserved1, reserved2, offset = struct.unpack_from('<IHHI', raw, 2)
    dib, width, height, planes, bits, compression, image_size = struct.unpack_from('<IiiHHII', raw, 14)
    colors = struct.unpack_from('<I', raw, 46)[0]
    important = struct.unpack_from('<I', raw, 50)[0]
    if (dib != 40 or size != len(raw) or reserved1 or reserved2 or offset != 54
            or not 1 <= width <= 8192 or not 1 <= height <= 8192 or width * height > 16 * 1024**2
            or planes != 1 or bits != 24 or compression != 0 or colors or important):
        _fail('variant', 'Counted-tail BMP requires its exact bottom-up BI_RGB24 header')
    pixels = ((width * 3 + 3) // 4) * 4 * height
    if image_size != pixels + 2 or len(raw) != offset + pixels + 2:
        _fail('variant', 'Counted-tail BMP requires exactly two bytes after its canonical pixel rows')
    result = bytearray(raw)
    struct.pack_into('<I', result, 34, pixels)
    return bytes(result)


@dataclass(frozen=True)
class _Snapshot:
    raw_sha256: str
    normalized_sha256: str
    frame_pins: tuple


def _primitive(value, depth=0, budget=None):
    budget = [2048] if budget is None else budget
    budget[0] -= 1
    if depth > 5 or budget[0] < 0:
        _fail('snapshot', 'Counted-tail BMP frame state exceeds its depth budget')
    kind = type(value)
    if kind in (str, bytes, int, bool, type(None)):
        if kind in (str, bytes) and len(value) > 1024:
            _fail('snapshot', 'Counted-tail BMP metadata exceeds its scalar budget')
        return kind.__name__, value
    if kind is tuple and len(value) <= 64:
        return 'tuple', tuple(_primitive(item, depth + 1, budget) for item in value)
    _fail('snapshot', 'Counted-tail BMP metadata must contain bounded immutable values')


def _identity(document):
    if (type(document) is not ImageDocument or type(document.raw) is not bytes
            or type(document.codec_id) is not str or type(document.api_version) is not int
            or document.api_version != 1 or type(document.frames) is not tuple
            or not 1 <= len(document.frames) <= 64 or type(document.state) is not _Snapshot):
        _fail('snapshot', 'Counted-tail BMP requires its exact native snapshot types')
    raw, codec_id, api_version = document.raw, document.codec_id, document.api_version
    state = document.state
    state_facts = state.raw_sha256, state.normalized_sha256, state.frame_pins
    frame_facts = []
    budget = [2048]
    for frame in document.frames:
        if (type(frame) is not ImageFrame or type(frame.frame_id) is not str
                or type(frame.png) is not bytes or type(frame.width) is not int or type(frame.height) is not int
                or type(frame.state) is not tuple):
            _fail('snapshot', 'Counted-tail BMP frame identity changed')
        frame_facts.append((frame.frame_id, frame.png, frame.width, frame.height, frame.state))
    frames = tuple((key, png, width, height, _primitive(opaque, budget=budget))
                   for key, png, width, height, opaque in frame_facts)
    return (codec_id, raw, api_version, frames,
            _primitive(state_facts[0], budget=budget), _primitive(state_facts[1], budget=budget),
            _primitive(state_facts[2], budget=budget))


class CountedTailBMPCodec:
    api_version = 1
    codec_id = 'vn_ponscripter:bmp-counted-tail2'
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        _config(config)

    def decode(self, raw, config):
        _config(config)
        normalized = _normalized(raw)
        inner = RasterImageCodec(self.codec_id, self.version).decode(normalized, {'format': 'bmp'})
        # Freeze our own public metadata while the delegate's freshly created
        # frames remain private. Caller snapshots never carry mapping callbacks.
        frames = tuple(replace(f, state=tuple(sorted(f.state.items()))) for f in inner.frames)
        pins = tuple((f.frame_id, f.width, f.height, sha256(f.png).hexdigest()) for f in frames)
        state = _Snapshot(sha256(raw).hexdigest(), sha256(normalized).hexdigest(), pins)
        return ImageDocument(self.codec_id, raw, frames, state)

    def encode(self, document, replacements, config):
        identity = _identity(document)
        raw = identity[1]
        _config(config)
        checked = self.decode(raw, {'variant': VARIANT})
        if identity != _identity(checked) or identity != _identity(document):
            _fail('snapshot', 'Counted-tail BMP snapshot changed')
        if not isinstance(replacements, Mapping):
            _fail('contract', 'Counted-tail BMP replacements must be a bounded frame mapping')
        known = {f.frame_id for f in checked.frames}
        targets = {}
        target_bytes = 0
        for key in replacements:
            if type(key) is not str or key not in known or key in targets or len(targets) >= len(known):
                _fail('unknown_frame', 'Counted-tail BMP target requires one of its native frame keys')
            value = replacements[key]
            if type(value) is not bytes or len(value) > MAX_BYTES:
                _fail('limit', 'Counted-tail BMP frame targets require bounded PNG bytes')
            target_bytes += len(value)
            if target_bytes > MAX_BYTES:
                _fail('limit', 'Counted-tail BMP aggregate targets exceed their byte budget')
            targets[key] = value
        if identity != _identity(document):
            _fail('snapshot', 'Counted-tail BMP source changed during caller callbacks')
        normalized = _normalized(raw)
        codec = RasterImageCodec(self.codec_id, self.version)
        inner = codec.decode(normalized, {'format': 'bmp'})
        encoded = codec.encode(inner, targets, {'format': 'bmp'})
        if encoded == normalized:
            return raw
        output = bytearray(encoded)
        output[34:38] = raw[34:38]
        output = bytes(output)
        if len(output) != len(raw) or output[:54] != raw[:54] or output[-2:] != raw[-2:]:
            _fail('verify', 'Counted-tail BMP header or opaque trailer changed')
        # Verify restored wire bytes independently re-enter the exact variant.
        if _normalized(output) != encoded:
            _fail('verify', 'Counted-tail BMP restoration changed native pixel data')
        return output
