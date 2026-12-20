# SPDX-License-Identifier: GPL-3.0-only
"""Read and write the two independent ERI frames used by character selection."""
from collections.abc import Mapping

from scriptneko.sdk import ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from .eri_gamma import SECTION, U64, decoded_pixels, encoded_pixels, envelope, fail

CODEC = 'vn_entis_plain:eri-two-frames'
CONFIG = {'variant': 'study-steady-character-select-keyframes'}
KEYS = ('frame-0', 'frame-1')
GEOMETRIES = {(433, 425), (429, 421), (444, 436)}


def fields(raw, offset, end):
    while offset < end:
        if end - offset < SECTION.size:
            fail('layout', 'Incomplete ERI frame section')
        label, size = SECTION.unpack_from(raw, offset)
        start = offset + SECTION.size
        if size > end - start:
            fail('layout', 'ERI section exceeds its container')
        yield label, start, size
        offset = start + size


def snapshots(raw):
    if type(raw) is not bytes or not 144 <= len(raw) <= 4 * 1024**2:
        fail('layout', 'Expected bounded ERI character frames')
    outer = tuple(fields(raw, 64, len(raw)))
    if tuple(item[0] for item in outer) != (b'Header  ', b'Stream  '):
        fail('layout', 'Expected an ERI header and stream')
    _, start, size = outer[0]
    header = [entry for entry in fields(raw, start, start + size) if entry[0] == b'FileHdr ']
    if len(header) != 1 or header[0][2] != 20:
        fail('layout', 'Expected an ERI file header')
    count_offset = header[0][1] + 12
    _, stream, size = outer[1]
    sections = tuple(fields(raw, stream, stream + size))
    if (int.from_bytes(raw[count_offset:count_offset+4], 'little') != 2
            or tuple(item[0] for item in sections) != (b'ImageFrm', b'ImageFrm')
            or U64.unpack_from(raw, 56)[0] != len(raw) - 64):
        fail('layout', 'Expected two independent full ERI frames')
    pieces = tuple(raw[pos-16:pos+length] for _, pos, length in sections)
    prefix = bytearray(raw[:stream])
    prefix[count_offset:count_offset+4] = b'\1\0\0\0'
    single = tuple(assemble(prefix, piece) for piece in pieces)
    layouts = tuple(envelope(frame) for frame in single)
    for item in layouts:
        if (item.width, item.height) not in GEOMETRIES or item.channels != 4 or item.block != 8:
            fail('variant', 'Unknown ERI character-frame geometry')
    return stream, pieces, single, layouts


def assemble(prefix, frames):
    output = bytearray(prefix)
    U64.pack_into(output, len(output)-8, len(frames))
    U64.pack_into(output, 56, len(output) + len(frames)-64)
    return bytes(output) + frames


class EriTwoFrames:
    api_version = 1
    codec_id = CODEC
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the exact Study Steady two-frame ERI variant')

    def decode(self, raw, config):
        self.validate_config(config)
        _, _, single, layouts = snapshots(raw)
        frames = tuple(ImageFrame(key, encode_rgba_png(info.width, info.height, decoded_pixels(frame, info)),
                                  info.width, info.height) for key, frame, info in zip(KEYS, single, layouts, strict=True))
        return ImageDocument(self.codec_id, raw, frames)

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping) or set(replacements) - set(KEYS):
            fail('snapshot', 'Expected an ERI two-frame snapshot and known frame replacements')
        baseline = self.decode(document.raw, config)
        if baseline != document:
            fail('snapshot', 'ERI two-frame snapshot changed')
        stream, pieces, single, layouts = snapshots(document.raw)
        output = list(pieces)
        for idx, (key, info) in enumerate(zip(KEYS, layouts, strict=True)):
            if key not in replacements:
                continue
            width, height, pixels = decode_png_rgba(replacements[key])
            if (width, height) != (info.width, info.height):
                fail('geometry', 'Replacement must keep the original ERI frame dimensions')
            if pixels != decode_png_rgba(baseline.frames[idx].png)[2]:
                output[idx] = encoded_pixels(single[idx], info, pixels)[stream:]
        if output == list(pieces):
            return document.raw
        return assemble(document.raw[:stream], b''.join(output))
