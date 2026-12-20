# SPDX-License-Identifier: GPL-3.0-only
"""Change visible indexed palette RGB entries without changing PNG index or alpha data."""

from io import BytesIO

from PIL import Image

from scriptneko.sdk import decode_png_rgba, encode_rgba_png

from . import short_png_resize as png


def stable_chunks(records):
    return tuple(record for tag, _, record in records if tag not in (b'IDAT', b'PLTE'))


def complete_chunks_except_palette(records):
    return tuple(record for tag, _, record in records if tag != b'PLTE')


def rebuild(raw, localized):
    size, _, color, original = png.native_header(raw, stock=True)
    if color != 3:
        png.fixed.refuse('Expected a native indexed Tokyo Dark PNG')
    width, height, target = decode_png_rgba(localized)
    if (width, height) != size:
        png.fixed.refuse('Keep the original PNG dimensions')
    before_palette, = [value for tag, value, _ in original if tag == b'PLTE']
    alphas = next((value for tag, value, _ in original if tag == b'tRNS'), b'')
    with Image.open(BytesIO(raw), formats=('PNG',)) as picture:
        if picture.mode != 'P':
            png.fixed.refuse('Expected the original PNG index plane')
        indices = picture.tobytes()
    if len(indices) * 4 != len(target):
        png.fixed.refuse('Unexpected PNG dimensions')
    desired = {}
    for offset, index in enumerate(indices):
        red_at = index * 3
        start = offset * 4
        rgb = target[start:start + 3]
        alpha = alphas[index] if index < len(alphas) else 255
        if target[start + 3] != alpha:
            png.fixed.refuse('Keep the original PNG alpha channel')
        if not alpha and rgb != before_palette[red_at:red_at + 3]:
            png.fixed.refuse('Fully transparent palette entries must remain unchanged')
        if desired.setdefault(index, rgb) != rgb:
            png.fixed.refuse('Pixels sharing a native palette index must retain one common RGB color')
    new_palette = bytearray(before_palette)
    for index, rgb in desired.items():
        new_palette[index * 3:index * 3 + 3] = rgb
    if new_palette == before_palette:
        return raw
    output = png.fixed.PNG + b''.join(
        png.fixed.chunk(tag, bytes(new_palette)) if tag == b'PLTE' else chunk
        for tag, _, chunk in original
    )
    frame, _, _, records = png.native_header(output, stock=False)
    if (len(output) != len(raw) or complete_chunks_except_palette(records) != complete_chunks_except_palette(original)
            or frame != size or png.fixed.pixels(output) != (size, target)):
        png.fixed.refuse('The palette edit changed the index stream or its native render')
    return output


def transport(original, output):
    size, _, _, before = png.native_header(original, stock=True)
    output_size, _, _, after = png.native_header(output, stock=False)
    if (original == output or len(original) != len(output) or size != output_size
            or complete_chunks_except_palette(before) != complete_chunks_except_palette(after)):
        png.fixed.refuse('Only exact same-extent palette RGB changes are supported in this slot')
    _, pixels = png.fixed.pixels(output)
    if rebuild(original, encode_rgba_png(*size, pixels)) != output:
        png.fixed.refuse('Expected the canonical approved palette preparation')
    return 'equal'
