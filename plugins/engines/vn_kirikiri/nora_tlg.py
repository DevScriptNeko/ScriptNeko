# SPDX-License-Identifier: GPL-3.0-only
"""Individual BGRA rasters. Preserve position and link tags without resolving paths."""
import re
from struct import pack, unpack_from

from scriptneko.sdk import GameAssetError
from . import tlg5

HEADER = b'TLG6.0\0raw\x1a\x04\0\0\0'
VARIANT = tlg5.NORA_VARIANT


def _require(ok):
    if not ok:
        raise GameAssetError('variant', 'Expected a supported Nora four-channel raster and unchanged native tags')


def _parts(raw):
    _require(type(raw) is bytes and 31 <= len(raw) <= tlg5.MAX_BYTES)
    if raw.startswith(tlg5.WRAPPED):
        size, = unpack_from('<I', raw, 11)
        _require(31 <= size <= len(raw) - 23)
        body, tags = raw[15:15 + size], raw[15 + size:]
        _require(tags[:4] == b'tags' and len(tags) == 8 + int.from_bytes(tags[4:8], 'little') <= 100)
        fields = []
        pos = 8
        for key in b'1234':
            m = re.match(rb'1:([1-4])=([0-9]{1,2}):', tags[pos:])
            _require(m and m[1][0] == key)
            n = int(m[2])
            pos += m.end()
            _require(m[2] == str(n).encode() and tags[pos+n:pos+n+1] == b',')
            fields.append(tags[pos:pos+n])
            pos += n + 1
        link, x, y, mode = fields
        _require(pos == len(tags))
        if link:
            _require(re.fullmatch(rb'[A-Za-z0-9_]{18}\.tlg', link) and mode == b'4|0')
        else:
            _require(mode == b'-1|-1' and x.endswith(b'|0') and y.endswith(b'|0'))
        for value in (x, y):
            _require(re.fullmatch(rb'(?:0|-?[1-9]\d{0,3})\|(?:0|-?[1-9]\d{0,3})', value))
    else:
        body, tags = raw, b''
    _require(body.startswith(HEADER))
    w, h = unpack_from('<II', body, 15)
    _require(0 < w <= 3000 and 0 < h <= 1700 and w*h <= 5*1024**2)
    _require(tags or (w, h) == (360, 360))
    return body, tags


def _engine():
    try:
        from . import tlg6
    except ImportError as error:
        raise GameAssetError('codec_unavailable', 'TLG6 requires NumPy') from error
    return tlg6


def decode(raw):
    body, tags = _parts(raw)
    image = _engine().decode(body)
    h, w, _ = image.shape
    return tlg5.Native(w, h, 8, bool(tags), image[:, :, [2, 1, 0, 3]].tobytes())


def encode(raw, pixels):
    body, tags = _parts(raw)
    engine = _engine()
    original = engine.decode(body)
    _require(type(pixels) is bytes and len(pixels) == original.size)
    edited = engine.np.frombuffer(pixels, engine.np.uint8).reshape(original.shape)[:, :, [2, 1, 0, 3]]
    if engine.np.array_equal(original, edited):
        return raw
    updated = engine.encode(body, original, edited)
    out = tlg5.WRAPPED + pack('<I', len(updated)) + updated + tags if tags else updated
    _require(decode(out).pixels == pixels)
    return out


def verify_edit(old, new):
    # Re-encode with the old predictor table. No change to metadata or dimensions.
    _require(_parts(old)[1] == _parts(new)[1])
    before, after = decode(old), decode(new)
    _require((before.width, before.height) == (after.width, after.height))
    _require(encode(old, after.pixels) == new)
