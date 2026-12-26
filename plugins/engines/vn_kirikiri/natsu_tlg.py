# SPDX-License-Identifier: GPL-3.0-only
"""NatsuSemi ordinary TLG6 RGB and straight-alpha RGBA, including tagged TLG0."""
from struct import pack, unpack_from

from scriptneko.sdk import GameAssetError
from . import tlg5

VARIANT = 'natsusemi-tlg6-v1'
_PREFIX = b'TLG6.0\0raw\x1a'
_DIMENSIONS = {(False, 3): ((96, 96),), (False, 4): ((48, 24),),
               (True, 4): ((560, 120), (150, 40))}


def _require(ok):
    if not ok:
        raise GameAssetError('variant', 'Expected the reviewed NatsuSemi TLG6 dimensions and alpha mode')


def _parts(raw):
    _require(type(raw) is bytes and 31 <= len(raw) <= 2 * 1024**2)
    wrapped = raw.startswith(tlg5.WRAPPED)
    if wrapped:
        size, = unpack_from('<I', raw, 11)
        _require(size >= 31 and len(raw) == 15 + size + len(tlg5.ALPHA)
                 and raw[15 + size:] == tlg5.ALPHA)
        body = raw[15:15 + size]
    else:
        body = raw
    _require(body.startswith(_PREFIX) and body[12:15] == b'\0\0\0')
    planes = body[11]
    _require(unpack_from('<II', body, 15) in _DIMENSIONS.get((wrapped, planes), ()))
    return body, wrapped, planes


def candidate(raw):
    try:
        _parts(raw)
    except GameAssetError:
        return False
    return True


def _engine():
    try:
        from . import tlg6
    except ImportError as exc:
        raise GameAssetError('codec_unavailable', 'TLG6 requires NumPy') from exc
    return tlg6


def decode(raw):
    body, wrapped, planes = _parts(raw)
    image = _engine().decode(body, planes=planes)
    height, width, _ = image.shape
    return tlg5.Native(width, height, 8, wrapped, image[:, :, [2, 1, 0, 3]].tobytes(), planes)


def encode(raw, pixels):
    body, wrapped, planes = _parts(raw)
    engine = _engine()
    original = engine.decode(body, planes=planes)
    _require(type(pixels) is bytes and len(pixels) == original.size)
    edited = engine.np.frombuffer(pixels, engine.np.uint8).reshape(original.shape)[:, :, [2, 1, 0, 3]]
    if engine.np.array_equal(original, edited):
        return raw
    changed = engine.encode(body, original, edited, planes=planes)
    result = tlg5.WRAPPED + pack('<I', len(changed)) + changed + tlg5.ALPHA if wrapped else changed
    _require(decode(result).pixels == pixels)
    return result


def verify_edit(old, new):
    # The canonical writer keeps the source layout, selector table and wrapper.
    before, after = decode(old), decode(new)
    _require((before.width, before.height, before.channels, before.wrapped)
             == (after.width, after.height, after.channels, after.wrapped))
    _require(encode(old, after.pixels) == new)
