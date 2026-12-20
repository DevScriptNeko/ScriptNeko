# SPDX-License-Identifier: GPL-3.0-only
"""Recompress only edited BC3 blocks, retaining exact selector edits where possible."""
from io import BytesIO

from PIL import Image
from scriptneko.sdk import GameAssetError, decode_bc3_rgba, encode_bc3_palette_indices

from .dds_bc3 import DdsBC3PaletteCodec


def rgba_error(actual, requested):
    return sum((x-y)**2 for x, y in zip(actual, requested, strict=True))


def compressed_block(pixels, width, height):
    canvas = bytearray()
    for y in range(4):
        row = min(y, height - 1) * width
        for x in range(4):
            pixel = 4 * (row + min(x, width - 1))
            canvas.extend(pixels[pixel:pixel+4])
    with BytesIO() as stream, Image.frombytes('RGBA', (4, 4), bytes(canvas)) as image:
        image.save(stream, format='DDS', pixel_format='DXT5')
        dds = stream.getvalue()
    if len(dds) != 144 or dds[:4] != b'DDS ' or dds[84:88] != b'DXT5':
        raise GameAssetError('format', 'BC3 compressor did not emit a single legacy DXT5 block')
    return dds[128:]


def encode_edited_blocks(raw, width, height, requested, *, cancellation=None):
    """Exact BC3 edits first, with lossy recompression limited to edited blocks."""
    baseline = decode_bc3_rgba(raw, width, height, cancellation=cancellation)
    if type(requested) is not bytes or len(requested) != len(baseline):
        raise GameAssetError('image', 'BC3 target must use the native RGBA8 geometry')
    if requested == baseline:
        return raw
    columns = (width + 3) // 4
    result = bytearray(raw)
    for y in range(0, height, 4):
        if cancellation is not None:
            cancellation.check()
        for x in range(0, width, 4):
            block_width, block_height = min(4, width-x), min(4, height-y)
            spans = [slice(4 * (row*width + x), 4 * (row*width + x + block_width))
                     for row in range(y, y + block_height)]
            if all(baseline[span] == requested[span] for span in spans):
                continue
            begin = ((y//4)*columns + x//4) * 16
            old = raw[begin:begin+16]
            wanted = b''.join(requested[span] for span in spans)
            try:
                encoded = encode_bc3_palette_indices(old, block_width, block_height, wanted)
            except GameAssetError as error:
                if error.code != 'representability':
                    raise
                encoded = compressed_block(wanted, block_width, block_height)
                actual = decode_bc3_rgba(encoded, block_width, block_height)
                previous = b''.join(baseline[span] for span in spans)
                if rgba_error(actual, wanted) >= rgba_error(previous, wanted):
                    raise GameAssetError('representability', 'Edited pixels did not improve after BC3 compression')
            result[begin:begin+16] = encoded
    if cancellation is not None:
        cancellation.check()
    return bytes(result)


class DdsBC3RecompressCodec(DdsBC3PaletteCodec):
    codec_id = 'vn_mages_container:dds-bc3-recompress'
    variant = 'dds-legacy-dxt5-2d-single-mip-recompress-v1'

    def encode_payload(self, raw, width, height, pixels):
        return encode_edited_blocks(raw, width, height, pixels, cancellation=self.cancellation)
