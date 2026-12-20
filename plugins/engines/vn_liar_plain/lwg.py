# SPDX-License-Identifier: GPL-3.0-only
"""Plain LWG sprite bundles; keep entry geometry and opaque sprites intact."""
from collections.abc import Mapping
from dataclasses import dataclass
from struct import Struct

from scriptneko.sdk import ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from . import wcg

CONFIG = {'variant': 'lwg-flat-wcg-layers-v1'}
ID = 'vn_liar_plain:lwg'
HEADER = Struct('<4s5I')
ROW = Struct('<iiBIIB')
U32 = Struct('<I')
ENTRY_LIMIT = 128
LIMIT = 128 * 1024**2
VIEW_BYTES = 256 * 1024**2


@dataclass(frozen=True)
class Layer:
    ordinal: int
    record: int
    start: int
    size: int


def frame_key(layer):
    return f'layer-{layer.ordinal:04d}'


def inspect(raw):
    if type(raw) is not bytes or not HEADER.size + 4 <= len(raw) <= LIMIT:
        wcg.fail('limit', 'LWG native input exceeds its bound')
    magic, _, _, count, _, dir_size = HEADER.unpack_from(raw)
    payload = HEADER.size + dir_size + U32.size
    if magic != b'LG\x01\x00' or not 1 <= count <= ENTRY_LIMIT or payload > len(raw):
        wcg.fail('layout', 'LWG directory exceeds its native bounds')
    if U32.unpack_from(raw, payload - U32.size)[0] != len(raw) - payload:
        wcg.fail('layout', 'LWG payload length disagrees with the header')
    layers, ranges, pos = [], [], HEADER.size
    for ordinal in range(count):
        record = pos
        if pos + ROW.size > payload - U32.size:
            wcg.fail('layout', 'LWG record exceeds its directory')
        _, _, depth, relative, size, length = ROW.unpack_from(raw, pos)
        pos += ROW.size + length
        start = payload + relative
        if pos > payload - U32.size or start + size > len(raw):
            wcg.fail('layout', 'LWG layer exceeds its directory or payload')
        if size:
            ranges.append((start, start + size))
            if depth in (8, 40) and raw[start:start + 6] == wcg.MAGIC[:6]:
                layers.append(Layer(ordinal, record, start, size))
    ranges.sort()
    if pos != payload - U32.size or any(x > y for (_, x), (y, _) in zip(ranges, ranges[1:])):
        wcg.fail('layout', 'LWG directory length or layer overlap is invalid')
    return payload, tuple(layers)


class LiarLwg:
    api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            wcg.fail('config', 'Select the explicit plain LWG sprite variant')

    def decode(self, raw, config):
        self.validate_config(config)
        payload, layers = inspect(raw)
        frames, total = [], 0
        for layer in layers:
            w, h, rgba, _ = wcg.unpack(raw[layer.start:layer.start + layer.size], embedded=True)
            png = encode_rgba_png(w, h, rgba)
            total += len(png)
            if total > VIEW_BYTES:
                wcg.fail('limit', 'LWG editable PNGs exceed their byte bound')
            frames.append(ImageFrame(frame_key(layer), png, w, h))
        return ImageDocument(ID, raw, tuple(frames), (payload, layers))

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            wcg.fail('snapshot', 'LWG rebuild requires a native image snapshot and replacement mapping')
        baseline = self.decode(document.raw, config)
        if document != baseline or document.state != baseline.state:
            wcg.fail('snapshot', 'LWG source snapshot changed')
        changes = dict(replacements)
        if changes.keys() - {frame.frame_id for frame in baseline.frames}:
            wcg.fail('key', 'LWG replacement references an unknown layer')
        if not changes:
            return baseline.raw
        raw = baseline.raw
        payload, layers = baseline.state
        updated = bytearray(raw)
        for layer in layers:
            key = frame_key(layer)
            if key not in changes:
                continue
            original = raw[layer.start:layer.start + layer.size]
            w, h, rgba, hints = wcg.unpack(original, embedded=True)
            new_w, new_h, target = decode_png_rgba(changes[key])
            if (new_w, new_h) != (w, h):
                wcg.fail('geometry', 'LWG edits must retain original layer dimensions')
            if target == rgba:
                continue
            block = wcg.pack(w, h, target, hints, magic=original[:8])
            if len(updated) + len(block) > LIMIT:
                wcg.fail('limit', 'LWG rebuilt file exceeds its native bound')
            U32.pack_into(updated, layer.record + 9, len(updated) - payload)
            U32.pack_into(updated, layer.record + 13, len(block))
            updated.extend(block)
        if len(updated) == len(raw):
            return raw
        U32.pack_into(updated, payload - U32.size, len(updated) - payload)
        result = bytes(updated)
        fresh = self.decode(result, config)
        before = {frame.frame_id: frame.png for frame in baseline.frames}
        for frame in fresh.frames:
            if decode_png_rgba(frame.png) != decode_png_rgba(changes.get(frame.frame_id, before[frame.frame_id])):
                wcg.fail('verify', 'LWG reconstructed pixels differ')
        return result

