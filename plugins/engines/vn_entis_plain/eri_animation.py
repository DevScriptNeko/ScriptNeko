# SPDX-License-Identifier: GPL-3.0-only
"""Edit Study § Steady's lossless ERI interface animations."""
from collections.abc import Mapping
from struct import iter_unpack

from scriptneko.sdk import ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from .eri_gamma import U64, decoded_pixels, encoded_pixels, envelope, fail
from .eri_two_frames import assemble, fields

CODEC = 'vn_entis_plain:eri-indicator-animation'
CONFIG = {'variant': 'study-steady-eri-indicator-30frames'}
SYSTEM_CONFIG = {'variant': 'study-steady-eri-system-sequence'}
FULL = b'ImageFrm'
DELTA = b'DiffeFrm'


def inspect(raw, *, system=False):
    if type(raw) is not bytes or not 144 <= len(raw) <= (8 if system else 2) * 1024**2:
        fail('layout', 'Expected a bounded ERI indicator')
    outer = tuple(fields(raw, 64, len(raw)))
    if tuple(item[0] for item in outer) != (b'Header  ', b'Stream  '):
        fail('layout', 'Expected ERI header and stream records')
    _, header, size = outer[0]
    header_fields = tuple(fields(raw, header, header + size))
    if tuple(item[0] for item in header_fields) != (b'FileHdr ', b'ImageInf', b'descript', b'Sequence'):
        fail('layout', 'Expected the witnessed ERI indicator header layout')
    _, file_header, header_size = header_fields[0]
    _, sequence, sequence_size = header_fields[-1]
    count = int.from_bytes(raw[file_header+12:file_header+16], 'little')
    if (header_size != 20 or not 2 <= count <= 30 or sequence_size != count * 8
            or U64.unpack_from(raw, 56)[0] != len(raw) - 64):
        fail('layout', 'Expected a bounded original ERI frame sequence')
    timing = tuple(iter_unpack('<II', raw[sequence:sequence+sequence_size]))
    if ((not system and timing != tuple((i, 1) for i in range(30)))
            or (system and any(frame >= count for frame, _ in timing))):
        fail('layout', 'Unexpected ERI frame sequence or timing')
    _, start, size = outer[1]
    records = tuple(fields(raw, start, start + size))
    if len(records) != count or records[0][0] != FULL or any(tag not in (FULL, DELTA) for tag, _, _ in records):
        fail('layout', 'Expected a complete ERI frame followed by full or differential frames')
    original_header = raw[:start]
    prefix = bytearray(original_header)
    prefix[file_header+12:file_header+16] = b'\1\0\0\0'
    pieces = tuple(raw[pos-16:pos+length] for _, pos, length in records)
    return original_header, prefix, pieces


def decoded(raw, *, system=False):
    header, prefix, pieces = inspect(raw, system=system)
    frames = []
    for piece in pieces:
        single = assemble(prefix, FULL + piece[8:])
        info = envelope(single)
        if (info.block != 8 or (system and (info.channels not in (3, 4)
                or info.width * info.height * len(pieces) > 24_000_000))
                or (not system and ((info.width, info.height) not in {(41, 41), (42, 41)} or info.channels != 4))):
            fail('variant', 'Unexpected ERI animation dimensions or channel mode')
        pixels = decoded_pixels(single, info)
        if piece[:8] == DELTA:
            summed = bytearray((base + delta) & 255 for base, delta in zip(frames[-1][2], pixels, strict=True))
            if info.channels == 3:
                summed[3::4] = b'\xff' * (info.width * info.height)
            pixels = bytes(summed)
        frames.append((single, info, pixels))
    return header, pieces, frames


class EriIndicatorAnimation:
    api_version = 1
    codec_id = CODEC
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) not in (CONFIG, SYSTEM_CONFIG):
            fail('config', 'Select a qualified Study Steady ERI animation variant')

    def decode(self, raw, config):
        self.validate_config(config)
        _, _, frames = decoded(raw, system=config == SYSTEM_CONFIG)
        images = tuple(ImageFrame(f'frame-{i:02d}', encode_rgba_png(info.width, info.height, pixels), info.width, info.height)
                       for i, (_, info, pixels) in enumerate(frames))
        return ImageDocument(self.codec_id, raw, images)

    def encode(self, document, replacements, config):
        if (type(document) is not ImageDocument or not isinstance(replacements, Mapping)
                or set(replacements) - {frame.frame_id for frame in document.frames}):
            fail('snapshot', 'Expected an ERI indicator and valid frame replacements')
        baseline = self.decode(document.raw, config)
        if baseline != document:
            fail('snapshot', 'ERI indicator snapshot changed')
        header, original, frames = decoded(document.raw, system=config == SYSTEM_CONFIG)
        output = list(original)
        preceding = b''
        for i, (single, info, before) in enumerate(frames):
            target = before
            key = baseline.frames[i].frame_id
            if key in replacements:
                width, height, target = decode_png_rgba(replacements[key])
                if (width, height) != (info.width, info.height):
                    fail('geometry', 'ERI indicator replacements must keep frame dimensions')
                if info.channels == 3 and target[3::4] != b'\xff' * (width * height):
                    fail('nonrepresentable', 'Opaque ERI frames cannot introduce transparency')
            tag = original[i][:8]
            if target != before or (tag == DELTA and preceding != frames[i-1][2]):
                if tag == DELTA:
                    residual = bytearray((value - base) & 255 for value, base in zip(target, preceding, strict=True))
                    if info.channels == 3:
                        residual[3::4] = b'\xff' * (info.width * info.height)
                    target_bytes = bytes(residual)
                else:
                    target_bytes = target
                encoded = encoded_pixels(single, info, target_bytes)
                output[i] = tag + encoded[info.frame+8:]
            preceding = target
        if output == list(original):
            return document.raw
        return assemble(header, b''.join(output))
