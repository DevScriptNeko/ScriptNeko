# SPDX-License-Identifier: GPL-3.0-only
"""Manual RGB-plane proof for two pinned additive TLG6 members. No RGBA preview."""
from hashlib import sha256
from struct import pack, unpack_from

from scriptneko.sdk import GameAssetError

from . import tlg5


PATH = 'bgimage/toumei.tlg'
STOCK = '07603bba4c21e51ba9388b8c7546e081e025a765d6fcfacc896d5de8d5a8a64b'
ARCHIVES = {
    'data_jp.xp3': '6d3148d82c6f5df45825a0fa3d4992effc27a63f2e4a0a0f1a4773a0b7b08a79',
    'data_zh.xp3': 'f7270c467dc7814a946c0dc0e000d7826f4ff747ab85a541d2c2d9dd9720cb17',
}
WIDTH, HEIGHT = 800, 600
STOCK_SIZE = 2586
_MAX_SIZE = 8 * 1024**2


def _check(valid):
    if not valid:
        raise GameAssetError('variant', 'Expected the reviewed additive raster and its unchanged alpha plane')


def approved(slot, name, original):
    return (name == PATH and slot.title == 'morgana' and slot.locale in ('ja-window', 'zh-CN-window')
            and ARCHIVES.get(slot.path) == slot.digest and type(original) is bytes
            and sha256(original).hexdigest() == STOCK)


def _parts(raw):
    from . import tlg6
    _check(type(raw) is bytes and 46 < len(raw) <= _MAX_SIZE and raw.startswith(tlg5.WRAPPED))
    size, = unpack_from('<I', raw, 11)
    _check(31 <= size and raw[15 + size:] == tlg5.ADDALPHA)
    body = raw[15:15 + size]
    _check(body.startswith(tlg6.HEADER) and unpack_from('<II', body, 15) == (WIDTH, HEIGHT))
    image = tlg6.decode(body)
    _check(not image[:, :, 3].any())
    return body, image


def read_rgb(raw):
    """Native additive component values, not an ordinary color/alpha image."""
    _, image = _parts(raw)
    return image[:, :, 2::-1].tobytes()


def write_rgb(original, channels):
    """Reconstruct only from a pinned original. No conversion to or from straight alpha."""
    from . import tlg6
    _check(type(original) is bytes and len(original) == STOCK_SIZE and sha256(original).hexdigest() == STOCK)
    _check(type(channels) is bytes and len(channels) == WIDTH * HEIGHT * 3)
    body, image = _parts(original)
    if channels == image[:, :, 2::-1].tobytes():
        return original
    changed = image.copy()
    changed[:, :, 2::-1] = tlg6.np.frombuffer(channels, tlg6.np.uint8).reshape((HEIGHT, WIDTH, 3))
    payload = tlg6.encode(body, image, changed)
    result = tlg5.WRAPPED + pack('<I', len(payload)) + payload + tlg5.ADDALPHA
    _check(read_rgb(result) == channels)
    return result


def verify_edit(old, edited):
    _check(write_rgb(old, read_rgb(edited)) == edited)
