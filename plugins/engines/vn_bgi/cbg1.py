# SPDX-License-Identifier: GPL-3.0-only
"""Independent CBG1 image codec; structural provenance in CBG_FORMAT_FACTS.md."""
from collections.abc import Mapping
from collections import OrderedDict
from dataclasses import dataclass, fields
import heapq
import struct
from threading import RLock
import zlib

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

MAGIC = b'CompressedBG___\0'
CONFIG = {'variant': 'cbg1-gray8-bgr24-bgra32-v1'}
TALL_CONFIG = {'variant': 'cbg1-tall-gray8-bgr24-bgra32-v1'}
TILE_ROWS = 1024
MAX_BYTES = 128 * 1024**2
MAX_PIXELS = 16_000_000
MAX_CACHE_BYTES = 64 * 1024**2


def fail(code, message):
    raise GameAssetError(code, message)


def _represent(table, seed, *, encode):
    result = bytearray()
    for value in table:
        low = 20021 * (seed & 65535)
        high = (20021 * (seed >> 16) + seed * 346 + (low >> 16)) & 65535
        seed = ((high << 16) + (low & 65535) + 1) & 0xffffffff
        result.append((value + (high & 255) if encode else value - (high & 255)) & 255)
    return bytes(result)


def _integer(raw, position):
    value = 0
    for shift in range(0, 35, 7):
        if position >= len(raw):
            fail('truncated', 'CBG1 integer is truncated')
        byte = raw[position]
        position += 1
        value |= (byte & 127) << shift
        if value > 0xffffffff:
            fail('compression', 'CBG1 integer exceeds its unsigned field')
        if not byte & 128:
            return value, position
    fail('compression', 'CBG1 integer exceeds five bytes')


def _varint(value):
    result = bytearray()
    while value >= 128:
        result.append((value & 127) | 128)
        value >>= 7
    result.append(value)
    return bytes(result)


def _tree(table):
    weights, position = [], 0
    for symbol in range(256):
        weight, position = _integer(table, position)
        weights.append(weight)
    if position != len(table) or not 2 <= sum(bool(x) for x in weights) <= 256:
        fail('compression', 'CBG1 requires exactly 256 weights and at least two symbols')
    if sum(weights) > 0xffffffff:
        fail('limit', 'CBG1 Huffman weight arithmetic overflows')
    nodes = list(range(256))
    queue = [(weight, symbol) for symbol, weight in enumerate(weights) if weight]
    heapq.heapify(queue)
    while len(queue) > 1:
        left_weight, left = heapq.heappop(queue)
        right_weight, right = heapq.heappop(queue)
        ordinal = len(nodes)
        nodes.append((left, right))
        heapq.heappush(queue, (left_weight + right_weight, ordinal))
    root = queue[0][1]
    lookup = [None] * 1024
    pending = [(root, 0, 0)]
    while pending:
        node, prefix, depth = pending.pop()
        if depth > 32:
            fail('limit', 'CBG1 Huffman depth exceeds 32 bits')
        value = nodes[node]
        if type(value) is int:
            if depth <= 10:
                start = prefix << (10 - depth)
                lookup[start:start + (1 << (10 - depth))] = [(value, depth)] * (1 << (10 - depth))
        else:
            pending.append((value[1], (prefix << 1) | 1, depth + 1))
            pending.append((value[0], prefix << 1, depth + 1))
    return nodes, root, lookup


def _unpredict(residual, width, height, channels, check):
    """Map CBG borders to standard PNG filters, then use the public C decoder.

    CBG's first row is Sub. Later interiors are PNG Average; only their first
    pixel uses Up instead of Average. Add ceil(upper/2) to that pixel's encoded
    residual. The first-column actual values are an independent vertical sum.
    Channel permutation is deferred until prediction has finished.
    """
    stride = width * channels
    previous = bytearray(channels)
    # This PNG exists only as an input to the C decoder. Leave large canvases
    # compressed so an uncompressed intermediate cannot swell import memory.
    compressor = zlib.compressobj(0 if len(residual) <= 8 * 1024**2 else 1)
    compressed = bytearray()
    for y in range(height):
        check()
        start = y * stride
        for channel in range(channels):
            at = start + channel
            encoded = residual[at]
            if y:
                residual[at] = (encoded + (previous[channel] + 1) // 2) & 255
            previous[channel] = (encoded + previous[channel]) & 255
        compressed.extend(compressor.compress(b'\x03' if y else b'\x01'))
        compressed.extend(compressor.compress(memoryview(residual)[start:start + stride]))
    compressed.extend(compressor.flush())

    def chunk(kind, payload):
        return struct.pack('>I', len(payload)) + kind + payload + struct.pack('>I', zlib.crc32(kind + payload) & 0xffffffff)

    header = struct.pack('>IIBBBBB', width, height, 8, {1: 0, 3: 2, 4: 6}[channels], 0, 0, 0)
    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + chunk(b'IDAT', compressed) + chunk(b'IEND', b'')
    _, _, decoded = decode_png_rgba(png, atlas=True)
    rgba = bytearray(decoded)
    if channels != 1:
        rgba[0::4] = decoded[2::4]
        rgba[2::4] = decoded[0::4]
    check()
    return bytes(rgba)


def _huffman(raw, start, amount, nodes, root, check):
    """Compose eight scalar tree steps into bounded lazy byte transitions."""
    transitions = [None] * len(nodes)

    def row_for(state):
        check()
        row = [(state, b'', 0)]
        for depth in range(1, 9):
            children = []
            for node, output, last in row:
                for child in nodes[node]:
                    value = nodes[child]
                    if type(value) is int:
                        children.append((root, output + bytes((value,)), depth))
                    else:
                        children.append((child, output, last))
            row = children
        transitions[state] = row
        return row

    packed = bytearray()
    state = root
    extend = packed.extend
    for block in range(start, len(raw), 4096):
        check()
        end = min(block + 4096, len(raw))
        # Each input bit can finish at most one symbol. An earlier chunk cannot
        # reach the declared symbol count, so final-byte parsing stays separate.
        if amount - len(packed) > (end - block) * 8:
            for value in raw[block:end]:
                row = transitions[state]
                if row is None:
                    row = row_for(state)
                state, symbols, _last = row[value]
                extend(symbols)
            continue
        for position in range(block, end):
            value = raw[position]
            row = transitions[state]
            if row is None:
                row = row_for(state)
            before = state
            state, symbols, last = row[value]
            extend(symbols)
            if len(packed) >= amount:
                if len(packed) > amount:
                    del packed[-len(symbols):]
                    state = before
                    for shift in range(7, -1, -1):
                        state = nodes[state][(value >> shift) & 1]
                        if type(nodes[state]) is int:
                            packed.append(nodes[state])
                            state, last = root, 8 - shift
                            if len(packed) == amount:
                                break
                unused = 8 - last
                remaining = len(raw) - position - 1
                if unused + remaining * 8 > 31 or value & ((1 << unused) - 1) or any(raw[position + 1:]):
                    fail('trailing', 'CBG1 has unqualified trailing bits or bytes')
                check()
                return packed
    fail('truncated', 'CBG1 Huffman data is truncated')


@dataclass(frozen=True)
class _Snapshot:
    raw: bytes
    width: int
    height: int
    channels: int
    rgba: bytes


class Cbg1ImageCodec:
    api_version = 1
    codec_id = 'vn_bgi:cbg1'
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation
        self._cache = OrderedDict()
        self._cache_bytes = 0
        self._lock = RLock()

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def _tall_config(config):
        if not isinstance(config, Mapping):
            fail('config', 'Select an explicit grayscale/BGR/BGRA CBG1 native subset')
        selected = dict(config)
        if selected not in (CONFIG, TALL_CONFIG):
            fail('config', 'Select an explicit grayscale/BGR/BGRA CBG1 native subset')
        return selected == TALL_CONFIG

    def validate_config(self, config):
        self._tall_config(config)

    def native(self, raw, *, tall=False):
        self.check()
        if type(raw) is not bytes or not 48 <= len(raw) <= MAX_BYTES:
            fail('limit', 'CBG1 source exceeds its byte budget')
        if raw[:16] != MAGIC or raw[46:48] != b'\x01\0':
            fail('variant', 'Only explicit CBG header version1 is supported')
        width, height, bits = struct.unpack_from('<HHI', raw, 16)
        if bits not in (8, 24, 32):
            fail('variant', 'CBG1 requires grayscale8, BGR24 or BGRA32')
        max_height = 16384 if tall else 8192
        if not 1 <= width <= 8192 or not 1 <= height <= max_height or width * height > MAX_PIXELS:
            fail('limit', 'CBG1 canvas exceeds its pixel budget')
        with self._lock:
            cached = self._cache.get(raw)
            if cached is not None:
                self._cache.move_to_end(raw)
                return _Snapshot(raw, *cached[1])
        channels = bits // 8
        intermediate, seed, table_length = struct.unpack_from('<III', raw, 32)
        if not 1 <= intermediate <= MAX_BYTES or not 256 <= table_length <= 1280 or table_length > len(raw) - 48:
            fail('limit', 'CBG1 compression metadata exceeds its bounds')
        table = _represent(raw[48:48 + table_length], seed, encode=False)
        xor = 0
        for value in table:
            xor ^= value
        if sum(table) & 255 != raw[44] or xor != raw[45]:
            fail('checksum', 'CBG1 Huffman metadata failed its checksums')
        nodes, root, _ = _tree(table)
        start = 48 + table_length
        if intermediate > (len(raw) - start) * 8:
            fail('truncated', 'CBG1 Huffman stream cannot contain the declared symbol count')
        packed = _huffman(raw, start, intermediate, nodes, root, self.check)
        needed = width * height * channels
        residual = bytearray(needed)
        input_position = output_position = 0
        literal = True
        while output_position < needed:
            self.check()
            count, input_position = _integer(packed, input_position)
            if count > needed - output_position:
                fail('compression', 'CBG1 RLE exceeds its pixel buffer')
            if literal:
                if count > len(packed) - input_position:
                    fail('truncated', 'CBG1 literal run is truncated')
                residual[output_position:output_position + count] = packed[input_position:input_position + count]
                input_position += count
            output_position += count
            literal = not literal
        if input_position != len(packed):
            fail('trailing', 'CBG1 RLE has unconsumed bytes')
        rgba = _unpredict(residual, width, height, channels, self.check)
        weight = len(raw) + len(rgba) + 256
        if weight <= MAX_CACHE_BYTES:
            with self._lock:
                old = self._cache.pop(raw, None)
                if old is not None:
                    self._cache_bytes -= old[0]
                while self._cache and (len(self._cache) >= 2 or self._cache_bytes + weight > MAX_CACHE_BYTES):
                    _, removed = self._cache.popitem(last=False)
                    self._cache_bytes -= removed[0]
                self._cache[raw] = (weight, (width, height, channels, rgba))
                self._cache_bytes += weight
        return _Snapshot(raw, width, height, channels, rgba)

    @staticmethod
    def views(state, tall):
        if not tall:
            return (('image', 0, state.height),)
        rows = min(TILE_ROWS, 4_194_304 // state.width)
        return tuple((f'rows-{row:05d}', row, min(rows, state.height - row))
                     for row in range(0, state.height, rows))

    def decode(self, raw, config):
        tall = self._tall_config(config)
        state = self.native(raw, tall=tall)
        stride = state.width * 4
        frames = []
        for frame_id, start, height in self.views(state, tall):
            pixels = state.rgba[start * stride:(start + height) * stride]
            frames.append(ImageFrame(frame_id, encode_rgba_png(state.width, height, pixels), state.width, height))
        return ImageDocument(self.codec_id, raw, tuple(frames), state=state)

    def encode(self, document, replacements, config):
        tall = self._tall_config(config)
        if (type(document) is not ImageDocument or type(document.codec_id) is not str or document.codec_id != self.codec_id
                or type(document.api_version) is not int or document.api_version != 1
                or type(document.state) is not _Snapshot or type(document.frames) is not tuple
                or not isinstance(replacements, Mapping)):
            fail('snapshot', 'CBG1 requires its original immutable image snapshot')
        canonical = self.native(document.raw, tall=tall)
        if any(type(getattr(document.state, field.name)) is not type(getattr(canonical, field.name))
               or getattr(document.state, field.name) != getattr(canonical, field.name)
               for field in fields(_Snapshot)):
            fail('snapshot', 'CBG1 derived image metadata was changed')
        width, height = canonical.width, canonical.height
        stride = width * 4
        views = self.views(canonical, tall)
        if len(document.frames) != len(views):
            fail('snapshot', 'CBG1 public frame count was changed')
        for frame, (frame_id, start, rows) in zip(document.frames, views, strict=True):
            expected = canonical.rgba[start * stride:(start + rows) * stride]
            if (type(frame) is not ImageFrame or type(frame.frame_id) is not str
                    or frame.frame_id != frame_id or frame.state is not None
                    or type(frame.width) is not int or frame.width != width
                    or type(frame.height) is not int or frame.height != rows
                    or type(frame.png) is not bytes or decode_png_rgba(frame.png) != (width, rows, expected)):
                fail('snapshot', 'CBG1 public frame was changed')
        known = {frame_id: (start, rows) for frame_id, start, rows in views}
        replacements = dict(replacements)
        if set(replacements) - known.keys():
            fail('unknown_frame', 'CBG1 replacement uses an unknown frame')
        if not replacements:
            return canonical.raw
        if not tall:
            replacement = replacements['image']
            if type(replacement) is not bytes:
                fail('contract', 'CBG1 replacement must be immutable PNG bytes')
            new_width, new_height, rgba = decode_png_rgba(replacement)
            if (new_width, new_height) != (width, height):
                fail('dimensions', 'CBG1 native canvas cannot be resized')
        else:
            rgba = bytearray(canonical.rgba)
            for frame_id, (start, rows) in known.items():
                if frame_id not in replacements:
                    continue
                replacement = replacements[frame_id]
                if type(replacement) is not bytes:
                    fail('contract', 'CBG1 replacement must be immutable PNG bytes')
                new_width, new_height, pixels = decode_png_rgba(replacement)
                if (new_width, new_height) != (width, rows):
                    fail('dimensions', 'CBG1 view cannot be resized')
                rgba[start * stride:(start + rows) * stride] = pixels
        if rgba == canonical.rgba:
            return canonical.raw
        if canonical.channels != 4 and any(x != 255 for x in rgba[3::4]):
            fail('representation', 'CBG1 grayscale/BGR cannot store alpha')
        pixels = width * height
        native = bytearray(pixels * canonical.channels)
        if canonical.channels == 1:
            if rgba[0::4] != rgba[1::4] or rgba[0::4] != rgba[2::4]:
                fail('representation', 'CBG1 grayscale cannot store colour')
            native[:] = rgba[0::4]
        else:
            native[0::canonical.channels] = rgba[2::4]
            native[1::canonical.channels] = rgba[1::4]
            native[2::canonical.channels] = rgba[0::4]
            if canonical.channels == 4:
                native[3::4] = rgba[3::4]
        residual = bytearray(len(native))
        stride = width * canonical.channels
        for y in range(height):
            self.check()
            row = y * stride
            for x in range(stride):
                offset = row + x
                left = native[offset - canonical.channels] if x >= canonical.channels else 0
                upper = native[offset - stride] if y else 0
                prediction = (left + upper) // 2 if x >= canonical.channels and y else left + upper
                residual[offset] = (native[offset] - prediction) & 255
        packed = _varint(len(residual)) + residual
        table = bytes([1]) * 256
        header = bytearray(canonical.raw[:48])
        struct.pack_into('<III', header, 32, len(packed), struct.unpack_from('<I', header, 36)[0], len(table))
        header[44:46] = b'\0\0'  # 256 unit weights: sum mod256 and XOR are zero.
        result = bytes(header) + _represent(table, struct.unpack_from('<I', header, 36)[0], encode=True) + packed
        if len(result) > MAX_BYTES:
            fail('limit', 'CBG1 replacement exceeds its native byte budget')
        return result
