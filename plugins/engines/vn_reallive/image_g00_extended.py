"""Independent G00 palette / separate-region views from reviewed format facts.

See G00_EXTENDED_FORMAT_FACTS.md. No foreign implementation, game image,
scenario transform, key processing or runtime behavior is incorporated.
"""
from collections.abc import Mapping
from dataclasses import dataclass, fields
from hashlib import sha256
import struct

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png
from .image_g00 import G00ImageCodec

TYPE1 = 'g00-type1-indexed-v1'
TYPE1_FLUSH = 'g00-type1-indexed-flush-v1'
TYPE2 = 'g00-type2-regions-v1'
TYPE2_FLUSH = 'g00-type2-regions-flush-v1'
TYPE2_LINKED = 'g00-type2-linked-regions-v1'
TYPE2_SPARSE = 'g00-type2-sparse-regions-v1'
TYPE2_SPARSE_STRICT = 'g00-type2-sparse-strict-v1'
_TYPE2_VARIANTS = (TYPE2, TYPE2_FLUSH, TYPE2_LINKED, TYPE2_SPARSE, TYPE2_SPARSE_STRICT)
MAX_BYTES = 128 * 1024**2
MAX_CANVAS_PIXELS = 64_000_000
MAX_CANVAS_EDGE = 32767
MAX_TOTAL_PIXELS = 128_000_000
MAX_REGIONS = 4096
MAX_PARTS = 65536
MAX_FRAMES = 4096
MAX_FRAME_PIXELS = 16_000_000
TILE = 2048


def fail(code, message):
    raise GameAssetError(code, message)


def strict(first, second):
    if type(first) is not type(second):
        return False
    if type(first) in (str, bytes, int, bool, type(None)):
        return first == second
    if type(first) is tuple:
        return len(first) == len(second) and all(strict(a, b) for a, b in zip(first, second))
    if type(first) in (_Part, _Plane, _Native, _Snapshot):
        return all(strict(getattr(first, field.name), getattr(second, field.name)) for field in fields(first))
    return False


@dataclass(frozen=True)
class _Part:
    pixels_at: int
    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True)
class _Plane:
    ordinal: int
    region: tuple
    rect: tuple
    parts: tuple
    rgba: bytes
    coverage: bytes
    alias_of: int = -1


@dataclass(frozen=True)
class _Native:
    variant: str
    width: int
    height: int
    descriptor: int
    body: bytes
    palette: tuple
    planes: tuple
    encoded_tail: bytes = b''


@dataclass(frozen=True)
class _Snapshot:
    variant: str
    raw_digest: bytes
    native: _Native
    frames: tuple


class G00ExtendedImageCodec:
    api_version = 1
    codec_id = 'vn_reallive:g00-extended'
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation
        # This helper is our previously independently written byte-LZ codec.
        self._lz = G00ImageCodec(cancellation)

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def variant(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant'}
                or type(config['variant']) is not str or config['variant'] not in (TYPE1, TYPE1_FLUSH, *_TYPE2_VARIANTS)):
            fail('config', 'Extended G00 requires one explicit supported variant')
        return config['variant']

    def validate_config(self, config):
        self.variant(config)

    def _flush_body(self, packed, expanded):
        """Recognize only the separately established empty final flag group."""
        source = written = tokens = 0
        while written < expanded:
            if not tokens % 16384:
                self.check()
            if source >= len(packed):
                fail('compression', 'G00 flush stream has a truncated flag group')
            flags = packed[source]
            source += 1
            for bit in range(8):
                if written == expanded:
                    break
                tokens += 1
                if flags & (1 << bit):
                    if source >= len(packed):
                        fail('compression', 'G00 flush stream has a truncated literal')
                    source += 1
                    written += 1
                else:
                    if source + 2 > len(packed):
                        fail('compression', 'G00 flush stream has a truncated reference')
                    value = struct.unpack_from('<H', packed, source)[0]
                    source += 2
                    distance, count = value >> 4, (value & 15) + 2
                    if not 1 <= distance <= written or count > expanded - written:
                        fail('compression', 'G00 flush stream has an invalid reference or output overrun')
                    written += count
        tail = packed[source:]
        if tail and (tail != b'\0' or tokens % 8):
            fail('compression', 'G00 flush variant permits only one empty zero flag after eight-token groups')
        return self._lz._expand(packed[:source], expanded, 1), tail

    def _parse(self, raw, variant):
        self.check()
        if type(raw) is not bytes or not 13 <= len(raw) <= MAX_BYTES:
            fail('limit', 'Extended G00 native length exceeds its budget')
        kind, width, height = struct.unpack_from('<BHH', raw)
        if not 1 <= width <= MAX_CANVAS_EDGE or not 1 <= height <= MAX_CANVAS_EDGE or width * height > MAX_CANVAS_PIXELS:
            fail('limit', 'Extended G00 canvas exceeds its budget')
        if not ((kind == 1 and variant in (TYPE1, TYPE1_FLUSH)) or (kind == 2 and variant in _TYPE2_VARIANTS)):
            fail('variant', 'Extended G00 native type does not match its selected variant')
        regions, descriptor = (), 5
        if kind == 2:
            count = struct.unpack_from('<I', raw, 5)[0]
            if not 1 <= count <= MAX_REGIONS:
                fail('limit', 'Extended G00 region count exceeds its budget')
            descriptor = 9 + count * 24
            if descriptor + 8 > len(raw):
                fail('bounds', 'Extended G00 region directory is truncated')
            regions = tuple(struct.unpack_from('<6i', raw, 9 + ordinal * 24) for ordinal in range(count))
            if any(not (0 <= x1 <= x2 < width and 0 <= y1 <= y2 < height) for x1, y1, x2, y2, _, _ in regions):
                fail('clipping', 'Extended G00 regions require unsupported coordinate clipping')
        stored, expanded = struct.unpack_from('<II', raw, descriptor)
        if stored < 8 or descriptor + stored != len(raw):
            fail('bounds', 'Extended G00 stored length does not match its extent')
        if not 1 <= expanded <= MAX_BYTES:
            fail('limit', 'Extended G00 expanded bytes exceed their budget')
        encoded_tail = b''
        if variant in (TYPE1_FLUSH, TYPE2_FLUSH, TYPE2_LINKED, TYPE2_SPARSE):
            body, encoded_tail = self._flush_body(raw[descriptor + 8:], expanded)
        else:
            body = self._lz._expand(raw[descriptor + 8:], expanded, 1)
        if kind == 1:
            if len(body) < 2:
                fail('bounds', 'G00 palette header is truncated')
            count = struct.unpack_from('<H', body)[0]
            pixels_at = 2 + count * 4
            if not 1 <= count <= 256 or len(body) != pixels_at + width * height:
                fail('palette', 'G00 palette count or exact indexed extent is invalid')
            indexes = body[pixels_at:]
            if max(indexes) >= count:
                fail('palette', 'G00 pixel index exceeds its palette')
            palette = tuple(bytes((body[at + 2], body[at + 1], body[at], body[at + 3])) for at in range(2, pixels_at, 4))
            rgba = bytearray(width * height * 4)
            for channel in range(4):
                self.check()
                table = bytes(color[channel] for color in palette) + bytes(256 - count)
                rgba[channel::4] = indexes.translate(table)
            plane = _Plane(0, (), (0, 0, width, height), (_Part(pixels_at, 0, 0, width, height),), bytes(rgba), b'')
            return _Native(variant, width, height, descriptor, body, palette, (plane,), encoded_tail)
        count = len(regions)
        index_end = 4 + count * 8
        if len(body) < index_end or struct.unpack_from('<I', body)[0] != count:
            fail('index', 'G00 expanded block count differs from its region count')
        blocks = tuple(struct.unpack_from('<Ii', body, 4 + ordinal * 8) for ordinal in range(count))
        spans, positive, aliases = [], {}, {}
        for ordinal, (offset, length) in enumerate(blocks):
            if length == 0 and variant in (TYPE2_SPARSE, TYPE2_SPARSE_STRICT):
                if not index_end <= offset <= len(body):
                    fail('bounds', 'G00 empty region offset lies outside the expanded storage extent')
                continue
            if length < 0 and variant in (TYPE2_LINKED, TYPE2_SPARSE):
                owner = positive.get((offset, -length))
                if owner is None or regions[ordinal] != regions[owner]:
                    fail('alias', 'G00 linked region requires an exact prior positive block and identical descriptor')
                aliases[ordinal] = owner
                continue
            if length <= 0:
                fail('alias', 'G00 empty or duplicate signed block lengths are outside this variant')
            if offset < index_end or length < 116 or offset > len(body) or length > len(body) - offset:
                fail('bounds', 'G00 expanded block lies outside its extent')
            spans.append((offset, offset + length))
            positive[(offset, length)] = ordinal
        if any(first[1] > second[0] for first, second in zip(sorted(spans), sorted(spans)[1:])):
            fail('alias', 'G00 expanded physical blocks overlap or alias')
        planes, total_pixels, total_parts = [], 0, 0
        for ordinal, (region, (offset, length)) in enumerate(zip(regions, blocks)):
            self.check()
            if length == 0:
                # A source zero-length entry has no block or native pixel bytes.
                # Its exact offset/descriptor remains bound by the retained body.
                planes.append(_Plane(ordinal, region, (region[0], region[1], 0, 0), (), b'', b''))
                continue
            if ordinal in aliases:
                owner = planes[aliases[ordinal]]
                total_pixels += owner.rect[2] * owner.rect[3]
                if total_pixels > MAX_TOTAL_PIXELS:
                    fail('limit', 'G00 linked region views exceed the aggregate pixel budget')
                planes.append(_Plane(ordinal, region, owner.rect, owner.parts, owner.rgba, owner.coverage, owner.ordinal))
                continue
            block_type, part_count = struct.unpack_from('<HH', body, offset)
            total_parts += part_count
            if block_type != 1:
                fail('variant', 'G00 block type is unsupported')
            if total_parts > MAX_PARTS:
                fail('limit', 'G00 part count exceeds its budget')
            cursor, end, parts = offset + 116, offset + length, []
            for _ in range(part_count):
                self.check()
                if cursor + 92 > end:
                    fail('bounds', 'G00 part header is truncated')
                local_x, local_y = struct.unpack_from('<HH', body, cursor)
                part_width, part_height = struct.unpack_from('<HH', body, cursor + 6)
                x, y = region[0] + local_x, region[1] + local_y
                pixels_at = cursor + 92
                size = part_width * part_height * 4
                if (not part_width or not part_height or x + part_width > width
                        or y + part_height > height or size > end - pixels_at):
                    fail('clipping', 'G00 part requires clipping or exceeds its pixel extent')
                parts.append(_Part(pixels_at, x, y, part_width, part_height))
                cursor = pixels_at + size
            if cursor != end:
                fail('index', 'G00 part count does not consume its exact block extent')
            if not parts:
                planes.append(_Plane(ordinal, region, (region[0], region[1], 0, 0), (), b'', b''))
                continue
            left, top = min(part.x for part in parts), min(part.y for part in parts)
            view_width = max(part.x + part.width for part in parts) - left
            view_height = max(part.y + part.height for part in parts) - top
            total_pixels += view_width * view_height
            if total_pixels > MAX_TOTAL_PIXELS:
                fail('limit', 'G00 independent region views exceed their aggregate pixel budget')
            rgba, coverage = bytearray(view_width * view_height * 4), bytearray(view_width * view_height)
            for part in parts:
                for row in range(part.height):
                    if not row % 64:
                        self.check()
                    pixel_at = (part.y - top + row) * view_width + part.x - left
                    if any(coverage[pixel_at:pixel_at + part.width]):
                        fail('overlap', 'G00 parts overlap within one native region')
                    coverage[pixel_at:pixel_at + part.width] = b'\1' * part.width
                    at = part.pixels_at + row * part.width * 4
                    bgra = body[at:at + part.width * 4]
                    line = bytearray(len(bgra))
                    line[0::4], line[1::4], line[2::4], line[3::4] = bgra[2::4], bgra[1::4], bgra[0::4], bgra[3::4]
                    rgba[pixel_at * 4:(pixel_at + part.width) * 4] = line
            planes.append(_Plane(ordinal, region, (left, top, view_width, view_height), tuple(parts), bytes(rgba), bytes(coverage)))
        return _Native(variant, width, height, descriptor, body, (), tuple(planes), encoded_tail)

    @staticmethod
    def _tile_pixels(plane, x, y, width, height):
        stride = plane.rect[2] * 4
        return b''.join(plane.rgba[(y + row) * stride + x * 4:(y + row) * stride + (x + width) * 4] for row in range(height))

    def decode(self, raw, config):
        variant = self.variant(config)
        native = self._parse(raw, variant)
        frames, proofs, png_bytes, tiles = [], [], 0, {}
        for plane in native.planes:
            _, _, width, height = plane.rect
            if not width or not height:
                continue
            split = width * height > MAX_FRAME_PIXELS or width > 8192 or height > 8192
            edge = TILE if split else max(width, height)
            for y in range(0, height, edge):
                for x in range(0, width, edge):
                    self.check()
                    if len(frames) >= MAX_FRAMES:
                        fail('limit', 'G00 view count exceeds the SDK frame budget')
                    w, h = min(edge, width - x), min(edge, height - y)
                    key = 'palette' if variant in (TYPE1, TYPE1_FLUSH) else f'region-{plane.ordinal:04d}'
                    if plane.alias_of >= 0:
                        key += f'-alias-{plane.alias_of:04d}'
                    if split:
                        key += f'-tile-{y // TILE:03d}-{x // TILE:03d}'
                    frame_state = (plane.ordinal, plane.region, plane.rect, x, y)
                    storage = plane.alias_of if plane.alias_of >= 0 else plane.ordinal
                    tile_key = (storage, x, y, w, h)
                    png = tiles.get(tile_key)
                    if png is None:
                        png = encode_rgba_png(w, h, self._tile_pixels(plane, x, y, w, h))
                        tiles[tile_key] = png
                    png_bytes += len(png)
                    if png_bytes > 256 * 1024**2:
                        fail('limit', 'G00 PNG views exceed their aggregate byte budget')
                    frames.append(ImageFrame(key, png, w, h, state=frame_state))
                    proofs.append((key, w, h, frame_state, sha256(png).digest()))
        if not frames:
            fail('empty', 'G00 has no editable pixel storage in its regions')
        snapshot = _Snapshot(variant, sha256(raw).digest(), native, tuple(proofs))
        self.check()
        return ImageDocument(self.codec_id, raw, tuple(frames), snapshot)

    def _canonical(self, document, config):
        if (type(document) is not ImageDocument or type(document.api_version) is not int or document.api_version != 1
                or type(document.codec_id) is not str or document.codec_id != self.codec_id
                or type(document.raw) is not bytes or type(document.frames) is not tuple
                or type(document.state) is not _Snapshot):
            fail('snapshot', 'Extended G00 requires its original image document')
        captured_raw = document.raw
        canonical = self.decode(captured_raw, config)
        if (type(document.raw) is not bytes or document.raw != captured_raw
                or not strict(document.state, canonical.state) or len(document.frames) != len(canonical.frames)
                or any(type(first) is not ImageFrame or type(first.frame_id) is not str
                    or type(first.width) is not int or type(first.height) is not int or type(first.png) is not bytes
                    or first.frame_id != second.frame_id or first.width != second.width or first.height != second.height
                    or first.png != second.png or not strict(first.state, second.state)
                    for first, second in zip(document.frames, canonical.frames))):
            fail('snapshot', 'Extended G00 metadata or frames differ from the canonical native image')
        return canonical

    def encode(self, document, replacements, config):
        variant = self.variant(config)
        if not isinstance(replacements, Mapping) or any(type(key) is not str for key in replacements):
            fail('replacement', 'G00 replacements require a frame-id mapping')
        replacements = dict(replacements)
        if any(type(key) is not str for key in replacements):
            fail('replacement', 'G00 replacements require string frame IDs')
        self.check()
        canonical = self._canonical(document, {'variant': variant})
        if set(replacements) - {frame.frame_id for frame in canonical.frames}:
            fail('unknown_frame', 'G00 replacement references an absent region view')
        native, targets = canonical.state.native, {}
        for frame in canonical.frames:
            if frame.frame_id not in replacements:
                continue
            replacement = replacements[frame.frame_id]
            if type(replacement) is not bytes:
                fail('image', 'G00 replacement requires immutable bounded PNG bytes')
            if replacement == frame.png:
                continue
            width, height, rgba = decode_png_rgba(replacement)
            if (width, height) != (frame.width, frame.height):
                fail('dimensions', 'G00 replacements must retain their native view dimensions')
            ordinal, _, _, x, y = frame.state
            plane = native.planes[ordinal]
            if rgba == self._tile_pixels(plane, x, y, width, height):
                continue
            target = targets.setdefault(ordinal, bytearray(plane.rgba))
            for row in range(height):
                if not row % 64:
                    self.check()
                at = ((y + row) * plane.rect[2] + x) * 4
                target[at:at + width * 4] = rgba[row * width * 4:(row + 1) * width * 4]
        if not targets:
            return canonical.raw
        body = bytearray(native.body)
        if native.variant in (TYPE1, TYPE1_FLUSH):
            palette = {}
            for index, color in enumerate(native.palette):
                palette.setdefault(color, index)
            target = targets[0]
            plane = native.planes[0]
            pixels_at = plane.parts[0].pixels_at
            for index in range(native.width * native.height):
                if not index % 16384:
                    self.check()
                at = index * 4
                color = bytes(target[at:at + 4])
                if color == plane.rgba[at:at + 4]:
                    continue
                selected = palette.get(color)
                if selected is None:
                    fail('palette', 'G00 indexed edit requires an exact existing palette color')
                body[pixels_at + index] = selected
        else:
            if native.variant in (TYPE2_LINKED, TYPE2_SPARSE):
                normalized = {}
                for ordinal in targets:
                    plane = native.planes[ordinal]
                    owner = plane.alias_of if plane.alias_of >= 0 else ordinal
                    if owner in normalized:
                        continue
                    group = [value for value in native.planes if value.ordinal == owner or value.alias_of == owner]
                    wanted = [targets.get(value.ordinal, value.rgba) for value in group]
                    if any(value != wanted[0] for value in wanted[1:]):
                        fail('alias', 'G00 linked views must request identical pixels including unselected baselines')
                    normalized[owner] = wanted[0]
                targets = normalized
            for ordinal, target in targets.items():
                plane = native.planes[ordinal]
                # A view may contain holes, which have no native pixel storage.
                at = 0
                while True:
                    self.check()
                    first = plane.coverage.find(b'\0', at)
                    if first < 0:
                        break
                    end = plane.coverage.find(b'\1', first)
                    end = len(plane.coverage) if end < 0 else end
                    if any(target[first * 4:end * 4]):
                        fail('geometry', 'G00 edit paints pixels absent from the native parts')
                    at = end
                left, top, width, _ = plane.rect
                for part in plane.parts:
                    for row in range(part.height):
                        if not row % 64:
                            self.check()
                        at = ((part.y - top + row) * width + part.x - left) * 4
                        rgba = target[at:at + part.width * 4]
                        bgra = bytearray(len(rgba))
                        bgra[0::4], bgra[1::4], bgra[2::4], bgra[3::4] = rgba[2::4], rgba[1::4], rgba[0::4], rgba[3::4]
                        native_at = part.pixels_at + row * part.width * 4
                        body[native_at:native_at + len(bgra)] = bgra
        packed = self._lz._literals(body, 1)
        if native.variant in (TYPE1_FLUSH, TYPE2_FLUSH, TYPE2_LINKED, TYPE2_SPARSE) and len(body) % 8 == 0:
            packed += b'\0'
        result = canonical.raw[:native.descriptor] + struct.pack('<II', len(packed) + 8, len(body)) + packed
        if len(result) > MAX_BYTES:
            fail('limit', 'Rebuilt G00 exceeds its native byte budget')
        self.check()
        return result
