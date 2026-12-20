# SPDX-License-Identifier: GPL-3.0-only
"""Preserve Tokyo Dark static PNG structure while allowing a different IDAT extent."""

from io import BytesIO

from PIL import Image

from plugins.vn_tokyo_dark_selected import short_png as fixed
from scriptneko.sdk import MAX_SHORT_DELTA_BYTES as MAX_OUTPUT
from scriptneko.sdk import decode_png_rgba, encode_rgba_png


def metadata(chunks):
    return tuple((tag, record) for tag, _, record in chunks if tag != b'IDAT')


def native_header(raw, *, stock):
    limit = fixed.MAX_NATIVE_BYTES if stock else MAX_OUTPUT
    if type(raw) is not bytes or not 0 < len(raw) <= limit:
        fixed.refuse('Native PNG exceeds the short transport byte budget')
    chunks = fixed.chunks(raw, original=True)
    width, height, depth, color, compression, kind, interlace = fixed.HEADER.unpack(chunks[0][1])
    if (not 0 < width * height <= fixed.MAX_PIXELS or (compression, kind, interlace) != (0, 0, 0)
            or not (color == 6 and depth == 8 or color == 3 and depth in (1, 2, 4, 8))):
        fixed.refuse('Expected a qualified Tokyo Dark static native PNG')
    return (width, height), depth, color, chunks


def rebuild(original, target):
    size, depth, color, native = native_header(original, stock=True)
    width, height, desired = decode_png_rgba(target)
    if (width, height) != size:
        fixed.refuse('Keep the original PNG dimensions')
    _, before = fixed.pixels(original)
    if before == desired:
        return original
    if before[3::4] != desired[3::4]:
        fixed.refuse('Keep the original PNG alpha channel')
    with Image.open(BytesIO(original), formats=('PNG',)) as source:
        if color == 3:
            pixels = fixed.indexed_pixels(source, native, desired)
            image = Image.frombytes('P', size, pixels)
            image.putpalette(source.getpalette())
        else:
            image = Image.frombytes('RGBA', size, desired)
        with image, BytesIO() as buffer:
            image.save(buffer, 'PNG', bits=depth, compress_level=6)
            encoded = fixed.chunks(buffer.getvalue(), original=True)
    if encoded[0][1] != native[0][1]:
        fixed.refuse('The edited image cannot preserve the native pixel storage')
    payload = b''.join(part for tag, part, _ in encoded if tag == b'IDAT')
    records, wrote_idat = [], False
    for tag, _, raw_chunk in native:
        if tag == b'IDAT':
            if not wrote_idat:
                records.append(fixed.chunk(b'IDAT', payload))
                wrote_idat = True
        else:
            records.append(raw_chunk)
    output = fixed.PNG + b''.join(records)
    _, _, _, after = native_header(output, stock=False)
    if metadata(after) != metadata(native) or fixed.pixels(output) != (size, desired):
        fixed.refuse('Prepared pixels or PNG metadata differ from the approved image')
    return output


def transport(original, output):
    if original == output:
        fixed.refuse('Prepare a changed Tokyo Dark PNG before creating a patch')
    before_header = native_header(original, stock=True)
    after_header = native_header(output, stock=False)
    if before_header[:3] != after_header[:3] or metadata(before_header[3]) != metadata(after_header[3]):
        fixed.refuse('PNG chunk metadata, dimensions or native pixel storage changed')
    _, before = fixed.pixels(original)
    _, after = fixed.pixels(output)
    if before[3::4] != after[3::4] or before == after:
        fixed.refuse('Only the RGB channels can change in this transport scope')
    if rebuild(original, encode_rgba_png(*before_header[0], after)) != output:
        fixed.refuse('Expected the canonical approved PNG preparation')
    return 'equal' if len(original) == len(output) else 'resize'
