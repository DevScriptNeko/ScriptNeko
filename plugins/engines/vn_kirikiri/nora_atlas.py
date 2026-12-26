# SPDX-License-Identifier: GPL-3.0-only
"""Pinned Nora 4:4:4 JPEG scroll. Preserve untouched 8x8 blocks without recompression."""
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
from struct import unpack_from

from PIL import Image, ImageChops, ImageStat

from scriptneko.sdk import GameAssetError, ImageDocument, RasterImageCodec, decode_png_rgba

VARIANT = 'nora-atlas-v1'
CONFIG = {'format': 'jpeg', 'variant': VARIANT}
LOCAL = 'nora-atlas-local-v1'
LOCAL_CONFIG = {'format': 'jpeg', 'variant': LOCAL}
_STOCK = 'b4bcfba096437f412b73dee26ed4b111f5be196fbee90bcaaacf2d383af2c9e1'
# Everything before entropy coding is pinned. The only legal change to that
# header is substitution of the full baseline Huffman tables for the original
# optimized subset. APP metadata, sampling and quantization remain unchanged.
_PREFIX = 1033
_ORIGINAL = (1287, 'b0a3874a6292c2d8b695468465e908483fd139000f3794159acdc2536a0302e0')
_EXPORT = (1479, '6683c4c51c4c6f47d1ebb834fa86383177a44c1eb29afd9041403f0ec2bbb417')
_DHT = '5ebc37bcec6b3005bceb8fc87343cd406411c230ca688079c1a176c2cd6e37b4'
_WIDTH, _HEIGHT = 1232, 12000
_EDGE = 2048
_MAX = 24 * 1024**2
_SOS = bytes.fromhex('ffda000c03010002110311003f00')
_ERRORS = (OSError, ValueError, IndexError, SyntaxError, Image.DecompressionBombError)


def _require(ok):
    if not ok:
        raise GameAssetError('variant', 'Expected the reviewed Nora baseline JPEG atlas and exact tile layout')


def validate_config(config):
    _require(isinstance(config, Mapping) and len(config) == 2 and
             all(type(k) is str and type(config[k]) is str for k in config)
             and dict(config) in (CONFIG, LOCAL_CONFIG))


def is_stock(raw):
    return type(raw) is bytes and 0 < len(raw) <= _MAX and sha256(raw).hexdigest() == _STOCK


def _scan(raw, signature):
    size, expected = signature
    _require(type(raw) is bytes and size + 2 < len(raw) <= _MAX and raw.endswith(b'\xff\xd9')
             and sha256(raw[:size]).hexdigest() == expected)
    # No restart markers, second scans, post-scan metadata, or bytes after EOI.
    body = raw[size:-2]
    _require(body.count(b'\xff') == body.count(b'\xff\x00'))
    return body.replace(b'\xff\x00', b'\xff')


def _tables(data):
    """Expand canonical DHT codes to bounded direct lookups for the reviewed headers."""
    pos, codes, read = 0, {}, {}
    while pos < len(data):
        _require(data[pos:pos + 2] == b'\xff\xc4')
        end = pos + 2 + unpack_from('>H', data, pos + 2)[0]
        pos += 4
        _require(pos < end <= len(data))
        while pos < end:
            identity = data[pos]
            _require(identity in (0, 1, 16, 17) and identity not in codes)
            counts = data[pos + 1:pos + 17]
            pos += 17
            _require(len(counts) == 16 and pos + sum(counts) <= end)
            code, entries, table = 0, {}, [None] * 65536
            for width, count in enumerate(counts, 1):
                for symbol in data[pos:pos + count]:
                    _require(symbol not in entries and code < (1 << width) - 1)
                    entries[symbol] = code, width
                    prefix = code << (16 - width)
                    span = 1 << (16 - width)
                    table[prefix:prefix + span] = [(width, symbol)] * span
                    code += 1
                pos += count
                code <<= 1
            codes[identity] = entries
            read[identity] = table
    _require(set(read) == {0, 1, 16, 17})
    return read, codes


class _Reader:
    def __init__(self, data, tables):
        self.data = data + b'\xff\xff\xff'
        self.limit = len(data) * 8
        self.pos = 0
        self.tables = tables
        self.dc = [0, 0, 0]

    def _value(self, key):
        data, pos = self.data, self.pos
        i = pos >> 3
        _require(pos < self.limit)
        bits = ((data[i] << 16) | (data[i + 1] << 8) | data[i + 2]) >> (8 - (pos & 7))
        entry = self.tables[key][bits & 65535]
        _require(entry is not None)
        width, symbol = entry
        n = symbol & 15
        pos += width
        _require(pos + n <= self.limit)
        self.pos = pos + n
        if not n:
            return symbol, 0
        i = pos >> 3
        value = ((data[i] << 16) | (data[i + 1] << 8) | data[i + 2]) >> (24 - (pos & 7) - n)
        return symbol, value & ((1 << n) - 1)

    def block(self, channel):
        key = 0 if channel == 0 else 1
        n, value = self._value(key)
        _require(n <= 11)
        if n and value < (1 << (n - 1)):
            value -= (1 << n) - 1
        self.dc[channel] += value
        _require(-1024 <= self.dc[channel] <= 1023)
        ac, used = [], 1
        while used < 64:
            symbol, value = self._value(16 + key)
            ac.append((symbol, value))
            if symbol == 0:
                break
            _require(symbol == 240 or 1 <= (symbol & 15) <= 10)
            used += 1 + (symbol >> 4)
            _require(used <= 64)
        return self.dc[channel], ac

    def finish(self):
        bits = self.limit - self.pos
        _require(0 <= bits < 8)
        mask = (1 << bits) - 1
        _require(self.data[-4] & mask == mask)


class _Writer:
    def __init__(self, codes):
        self.codes = codes
        self.dc = [0, 0, 0]
        self.data = bytearray()
        self.pending = self.count = 0

    def _emit(self, table, symbol, value):
        prefix, size = self.codes[table][symbol]
        n = symbol & 15
        self.pending = (((self.pending << size) | prefix) << n) | value
        self.count += size + n
        while self.count >= 8:
            self.count -= 8
            self.data.append(self.pending >> self.count)
            self.pending &= (1 << self.count) - 1

    def block(self, channel, dc, ac):
        key = 0 if channel == 0 else 1
        delta = dc - self.dc[channel]
        self.dc[channel] = dc
        n = abs(delta).bit_length()
        _require(n <= 11)
        self._emit(key, n, delta if delta >= 0 else delta + (1 << n) - 1)
        for symbol, value in ac:
            self._emit(16 + key, symbol, value)

    def finish(self):
        if self.count:
            n = 8 - self.count
            self.data.append((self.pending << n) | ((1 << n) - 1))
        _require(len(self.data) <= _MAX)
        return bytes(self.data).replace(b'\xff', b'\xff\x00')


def _candidate(tile, qtables):
    """Pillow supplies the edited tile's JPEG quantized with the stock tables."""
    with BytesIO() as buf:
        tile.save(buf, format='JPEG', subsampling=0, qtables=qtables,
                  progressive=False, optimize=False)
        raw = buf.getvalue()
    with Image.open(BytesIO(raw)) as ref:
        _require(ref.quantization == qtables and ref.size == tile.size
                 and ref.layer == [(1, 1, 1, 0), (2, 1, 1, 1), (3, 1, 1, 1)])
    offset = raw.find(b'\xff\xc4')
    start = raw.find(_SOS, offset)
    _require(0 < offset < start and raw.endswith(b'\xff\xd9'))
    dht = raw[offset:start]
    _require(sha256(dht).hexdigest() == _DHT)
    return dht, raw[start + len(_SOS):-2].replace(b'\xff\x00', b'\xff')


def _blocks(before, after):
    """One byte per 8x8 block. A single changed pixel contributes at least 3."""
    with ImageChops.difference(before, after) as diff:
        red, green, blue = diff.split()
        with red, green, blue, ImageChops.lighter(red, green) as rg, ImageChops.lighter(rg, blue) as rgb:
            with rgb.point([0] + [255] * 255) as mask, mask.reduce(8) as reduced:
                return reduced.tobytes()


def _layout(frames):
    _require(len(frames) == (_HEIGHT + _EDGE - 1) // _EDGE)
    for i, frame in enumerate(frames):
        _require((frame.frame_id, frame.width, frame.height) ==
                 (f'tile-{i}-0', _WIDTH, min(_EDGE, _HEIGHT - i * _EDGE))
                 and frame.state['x'] == 0 and frame.state['y'] == i * _EDGE
                 and frame.state['native_width'] == _WIDTH and frame.state['native_height'] == _HEIGHT)


def decode(codec, raw, config):
    validate_config(config)
    kind = _ORIGINAL if is_stock(raw) else _EXPORT
    _scan(raw, kind)
    decoded = RasterImageCodec.decode(codec, raw, {'format': 'jpeg'})
    _layout(decoded.frames)
    return decoded


def _replacement(frame, png):
    _require(type(png) is bytes and 0 < len(png) <= 32 * 1024**2)
    width, height, rgba = decode_png_rgba(png)
    _require((width, height) == (frame.width, frame.height))
    with Image.frombytes('RGBA', (width, height), rgba) as tile:
        _require(tile.getextrema()[3] == (255, 255))
        return tile.convert('RGB')


def _splice(raw, updates):
    layout = _ORIGINAL if is_stock(raw) else _EXPORT
    old_size = layout[0]
    old = _Reader(_scan(raw, layout), _tables(raw[_PREFIX:old_size - len(_SOS)])[0])
    with Image.open(BytesIO(raw)) as original:
        original.load()
        # A full set also covers new DC differences at a tile boundary.
        with Image.new('RGB', (8, 8)) as seed:
            dht, _ = _candidate(seed, original.quantization)
        tables, codes = _tables(dht)
        sink = _Writer(codes)
        for y in range(0, _HEIGHT, _EDGE):
            height = min(_EDGE, _HEIGHT - y)
            candidate = None
            if y in updates:
                frame, png = updates[y]
                with _replacement(frame, png) as tile, original.crop((0, y, _WIDTH, y + height)) as src:
                    mask = _blocks(src, tile)
                    candidate_dht, body = _candidate(tile, original.quantization)
                    _require(candidate_dht == dht)
                    candidate = _Reader(body, tables)
            for block_row in range(height // 8):
                for block_col in range(_WIDTH // 8):
                    use = candidate and mask[block_row * (_WIDTH // 8) + block_col]
                    for channel in range(3):
                        before = old.block(channel)
                        if candidate:
                            after = candidate.block(channel)
                        sink.block(channel, *(after if use else before))
                _require(len(sink.data) <= _MAX)
            if candidate:
                candidate.finish()
        old.finish()
    return raw[:_PREFIX] + dht + _SOS + sink.finish() + b'\xff\xd9'


def verify_edit(old, new):
    _require(is_stock(old))
    if old == new:
        return
    scan = _scan(new, _EXPORT)
    reader = _Reader(scan, _tables(new[_PREFIX:_EXPORT[0] - len(_SOS)])[0])
    for _ in range((_WIDTH // 8) * (_HEIGHT // 8)):
        for channel in range(3):
            reader.block(channel)
    reader.finish()
    try:
        with Image.open(BytesIO(new)) as image:
            _require(image.format == 'JPEG' and image.mode == 'RGB' and image.size == (_WIDTH, _HEIGHT))
            image.load()
    except _ERRORS as exc:
        raise GameAssetError('variant', 'Invalid Nora JPEG atlas') from exc


def encode(codec, document, replacements, config):
    validate_config(config)
    _require(type(document) is ImageDocument and isinstance(replacements, Mapping))
    checked = decode(codec, document.raw, config)
    _require(document == checked and document.state == checked.state and
             all(a.state == b.state for a, b in zip(document.frames, checked.frames, strict=True)))
    frames = {f.frame_id: f for f in checked.frames}
    updates, seen = {}, set()
    for key in replacements:
        _require(type(key) is str and key in frames and key not in seen)
        seen.add(key)
        frame, png = frames[key], replacements[key]
        if type(png) is bytes and png == frame.png:
            continue
        with _replacement(frame, png) as tile:
            data = decode_png_rgba(frame.png)[2]
            with Image.frombytes('RGBA', tile.size, data) as original, original.convert('RGB') as rgb:
                if tile.tobytes() != rgb.tobytes():
                    updates[frame.state['y']] = (frame, png)
    if not updates:
        return checked.raw
    _require(is_stock(checked.raw) or dict(config) == LOCAL_CONFIG)
    try:
        raw = _splice(checked.raw, updates)
        _scan(raw, _EXPORT)
        with Image.open(BytesIO(raw)) as fresh:
            for frame in checked.frames:
                y = frame.state['y']
                selected = y in updates
                png = updates[y][1] if selected else frame.png
                with fresh.crop((0, y, _WIDTH, y + frame.height)) as got, _replacement(frame, png) as expected:
                    with ImageChops.difference(got, expected) as diff:
                        if not selected:
                            _require(diff.getbbox() is None)
                        else:
                            _require(max(ImageStat.Stat(diff).mean) <= 2.0)
                            with _replacement(frame, frame.png) as original:
                                changed = _blocks(original, expected)
                                actual = _blocks(original, got)
                                _require(any(actual) and all(a or not b for a, b in zip(changed, actual, strict=True)))
    except _ERRORS as exc:
        raise GameAssetError('variant', 'Invalid Nora JPEG atlas replacement') from exc
    return raw
