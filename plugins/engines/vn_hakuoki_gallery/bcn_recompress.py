"""Opt-in same-extent BC1/BC3 recompression using the bundled Pillow encoder.

SPDX-License-Identifier: GPL-3.0-only
No third-party encoder source is copied. Native compression is lossy; unchanged
blocks remain exact and changed pixels use the decoded DDS quantized reference.
"""
from io import BytesIO

import numpy as np
from PIL import Image, __version__ as PILLOW_VERSION

from scriptneko.sdk import GameAssetError, decode_bc1_rgba, decode_bc3_rgba


def fail(message):
    raise GameAssetError('bcn-recompression', message)


def recompress(original, width, height, pixels, compression):
    if (type(original) is not bytes or type(pixels) is not bytes
            or type(width) is not int or type(height) is not int
            or not 1 <= width <= 8192 or not 1 <= height <= 8192
            or width*height > 8_300_000 or len(pixels) != width*height*4
            or compression not in ('DXT1', 'DXT5') or PILLOW_VERSION != '12.3.0'):
        fail('Expected the qualified bounded BC1/BC3 encoder contract')
    block = 8 if compression == 'DXT1' else 16
    columns, rows = (width+3)//4, (height+3)//4
    if len(original) != columns*rows*block:
        fail('Original BCn payload extent differs from native geometry')
    decode = decode_bc1_rgba if block == 8 else decode_bc3_rgba
    old_pixels = decode(original, width, height)
    if old_pixels == pixels:
        return original
    target = np.frombuffer(pixels, np.uint8).reshape(height, width, 4)
    if block == 8 and np.any((target[:, :, 3] != 0) & (target[:, :, 3] != 255)):
        fail('BC1 stores only alpha0/255; use binary alpha for this native texture')
    old = np.frombuffer(old_pixels, np.uint8).reshape(height, width, 4)
    # Pad owned edge pixels explicitly: no encoder out-of-image channels are read.
    pad = ((0, rows*4-height), (0, columns*4-width), (0, 0))
    padded = np.pad(target, pad, mode='edge')
    padded_old = np.pad(old, pad, mode='edge')
    changed = np.any((padded != padded_old).reshape(rows, 4, columns, 4, 4), axis=(1, 3, 4)).reshape(-1)
    with Image.frombytes('RGBA', (columns*4, rows*4), padded.tobytes()) as image:
        output = BytesIO()
        image.save(output, format='DDS', pixel_format=compression)
    dds = output.getvalue()
    if (len(dds) != 128+len(original) or dds[:4] != b'DDS '
            or dds[84:88] != compression.encode('ascii')):
        fail('Encoder returned an unexpected DDS header or native extent')
    encoded = np.frombuffer(dds[128:], dtype=f'V{block}').copy()
    old_blocks = np.frombuffer(original, dtype=f'V{block}')
    encoded[~changed] = old_blocks[~changed]
    result = encoded.tobytes()
    # Independent loader agreement is required on every emitted native payload.
    with Image.open(BytesIO(dds[:128]+result)) as image:
        reference = image.convert('RGBA').crop((0, 0, width, height)).tobytes()
    if decode(result, width, height) != reference:
        fail('Independent DDS and native BCn decoders disagree')
    return result
