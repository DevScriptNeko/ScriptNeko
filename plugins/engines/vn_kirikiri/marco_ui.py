# SPDX-License-Identifier: GPL-3.0-only
"""Marco interface artwork. Single DIB cursors and one JPEG with a large, pinned APP prefix."""
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
from struct import unpack_from

from PIL import Image, ImageChops, ImageStat

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


CURSOR = {'variant': 'marco-ui-cursor-v1'}
THUMB = {'variant': 'marco-ui-thumb-v1', 'format': 'jpeg'}
_STOCK = 'a3bc2d03e42dbe649631f71c897382781ea339b7391ea3439b45ce846ec34d51'
_APP_SIZE = 15_921_730
_APP = '55e1504ec7fb353de884e1128e059d8f8bacea99fab3a11b7df674dc77d469a1'
_SIZE = (288, 162)
_EXPORT_HEADER = '3bb9bea17ae27193fb3459e16187484fa2f2c3c32febbb08d47f65d231b64726'


def _require(ok):
    if not ok:
        raise GameAssetError('variant', 'Expected the reviewed Marco interface image layout')


def _mask(width, height, bottom_up):
    stride = ((width + 31) // 32) * 4
    bitmap = bytearray(stride * height)
    for n, alpha in enumerate(bottom_up[3::4]):
        if not alpha:
            y, x = divmod(n, width)
            bitmap[y * stride + x // 8] |= 128 >> (x % 8)
    return bytes(bitmap)


def _flip(width, pixels):
    # Self-inverse RGBA top-down <-> BGRA bottom-up.
    stride = width * 4
    data = bytearray().join(pixels[i:i + stride] for i in range(len(pixels) - stride, -1, -stride))
    data[::4], data[2::4] = data[2::4], data[::4]
    return bytes(data)


def cursor(raw):
    _require(type(raw) is bytes and 62 <= len(raw) <= 9000)
    reserved, kind, count, w, h, palette, zero, x, y, size, offset = unpack_from('<HHHBBBBHHII', raw)
    _require(not (reserved or palette or zero) and count == 1 and offset == 22 and size + offset == len(raw))
    _require((kind == 2 and (w, h, x, y) == (32, 32, 15, 0))
             or (kind == 1 and (w, h) in ((45, 45), (37, 34)) and (x, y) == (1, 32)))
    byte_count = 4 * w * h
    header = unpack_from('<IiiHHIIiiII', raw, offset)
    _require(header == (40, w, 2 * h, 1, 32, 0, byte_count if kind == 1 else 0,
                        2835 if kind == 1 else 0, 2835 if kind == 1 else 0, 0, 0))
    plane = raw[62:62 + byte_count]
    _require(len(plane) == byte_count and raw[62 + byte_count:] == _mask(w, h, plane))
    return w, h, _flip(w, plane)


def cursor_frame(raw):
    w, h, pixels = cursor(raw)
    return ImageFrame('cursor', encode_rgba_png(w, h, pixels), w, h)


def write_cursor(raw, edits):
    w, h, original = cursor(raw)
    _require(type(edits) is dict and edits.keys() <= {'cursor'})
    if not edits:
        return raw
    width, height, pixels = decode_png_rgba(edits['cursor'])
    _require((w, h) == (width, height))
    if pixels == original:
        return raw
    plane = _flip(w, pixels)
    result = raw[:62] + plane + _mask(w, h, plane)
    _require(cursor(result) == (w, h, pixels))
    return result


def verify_cursor(old, raw):
    cursor(old)
    cursor(raw)
    _require(old[:62] == raw[:62])


def stock_thumb(raw):
    return type(raw) is bytes and len(raw) == 15_937_160 and sha256(raw).hexdigest() == _STOCK


def _thumb_pixels(raw):
    from .seven_days_jpeg import header
    _require(type(raw) is bytes and _APP_SIZE + 32 <= len(raw) <= _APP_SIZE + 1024**2
             and raw[:2] == b'\xff\xd8' and raw.endswith(b'\xff\xd9'))
    _require(sha256(memoryview(raw)[2:2 + _APP_SIZE]).hexdigest() == _APP)
    # APP1/13/14 are byte-pinned, with ordinary orientation and Adobe transform
    # 1. Never parse those 15.9 MB of ancillary data as image instructions.
    body = raw[:2] + raw[2 + _APP_SIZE:]
    if not stock_thumb(raw):
        _require(len(body) > 607 and sha256(body[:605]).hexdigest() == _EXPORT_HEADER
                 and b'\xff' not in body[605:-2].replace(b'\xff\0', b''))
    markers, coding = header(body)
    _require(not markers and coding == body)
    try:
        with Image.open(BytesIO(body), formats=('JPEG',)) as image:
            _require(image.size == _SIZE and image.mode == 'RGB' and not image.info.get('progressive')
                     and image.layer == [(1, 1, 1, 0), (2, 1, 1, 1), (3, 1, 1, 1)])
            image.load()
            _require(not image.applist)
            with image.convert('RGBA') as rgba:
                return rgba.tobytes()
    except (OSError, ValueError, SyntaxError, IndexError, Image.DecompressionBombError) as error:
        raise GameAssetError('variant', 'Invalid Marco JPEG pixel stream') from error


def thumb_document(codec_id, raw):
    pixels = _thumb_pixels(raw)
    frame = ImageFrame('image', encode_rgba_png(*_SIZE, pixels), *_SIZE)
    return ImageDocument(codec_id, raw, (frame,))


def verify_thumb(old, raw):
    _require(stock_thumb(old))
    _thumb_pixels(raw)


def write_thumb(codec_id, document, replacements):
    from .seven_days_jpeg import header
    _require(type(document) is ImageDocument and isinstance(replacements, Mapping))
    raw = document.raw
    inspected = thumb_document(codec_id, raw)
    updates = dict(replacements)
    _require(len(updates) == len(replacements) and updates.keys() <= {'image'}
             and inspected == document and document.state is None and all(f.state is None for f in document.frames))
    if not updates:
        return raw
    w, h, pixels = decode_png_rgba(updates['image'])
    _require((w, h) == _SIZE and pixels[3::4] == b'\xff' * (w * h))
    if pixels == decode_png_rgba(inspected.frames[0].png)[2]:
        return raw
    with Image.frombytes('RGBA', _SIZE, pixels) as rgba, rgba.convert('RGB') as image:
        stream = BytesIO()
        image.save(stream, format='JPEG', quality=100, subsampling=0, progressive=False)
        _, coding = header(stream.getvalue())
        result = raw[:2 + _APP_SIZE] + coding[2:]
        with Image.frombytes('RGBA', _SIZE, _thumb_pixels(result)) as fresh, fresh.convert('RGB') as back:
            with ImageChops.difference(image, back) as delta:
                _require(max(ImageStat.Stat(delta).mean) <= 2.0)
    return result
