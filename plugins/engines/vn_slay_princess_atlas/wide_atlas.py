# SPDX-License-Identifier: GPL-3.0-only
"""Exact Slay the Princess LA8 tile adapter over the existing PNG pixel engine."""

from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import struct
import warnings
import zlib

from PIL import Image
from scriptneko.sdk import PNG_SIGNATURE, TILE_EDGE, ImageOutputBuffer
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

CODEC_ID = 'vn_slay_princess_atlas:wide-la8-png'
VARIANT = 'slay-pristine-cut-14000x6968-la8-tiles-v1'
CONFIG = {'variant': VARIANT}
WIDTH, HEIGHT = 14_000, 6_968
MAX_NATIVE = 64 * 1024**2
MAX_VIEW_BYTES = 256 * 1024**2
NATIVE_STRIDE = 2 * WIDTH + 1
NATIVE_FILTERED_BYTES = NATIVE_STRIDE * HEIGHT
NATIVE_HEADER = struct.pack('>IIBBBBB', WIDTH, HEIGHT, 8, 4, 0, 0, 0)
FIXED_ANCILLARY = (
    (b'iCCP', '756a60dd743e4c2153b9e15463f6d70be42ff0c3a50957abb26c6b96aeba1eff'),
    (b'pHYs', '2c7e8189db6da891d79f1284335d374ecb2a985883d73bb9f069740e099b122d'),
    (b'iTXt', '667aebcaf713ddf926db6f7fc11e0530d9f79322c4e3b1e084541c9beaa99b74'),
)
LAYOUT = tuple(
    (f'tile-{y // TILE_EDGE}-{x // TILE_EDGE}', x, y,
     min(TILE_EDGE, WIDTH-x), min(TILE_EDGE, HEIGHT-y))
    for y in range(0, HEIGHT, TILE_EDGE) for x in range(0, WIDTH, TILE_EDGE)
)


def require(condition, code, explanation):
    if not condition:
        raise GameAssetError(code, explanation)


def envelope(raw, *, native_metadata):
    require(type(raw) is bytes and 57 <= len(raw) <= MAX_NATIVE and raw.startswith(PNG_SIGNATURE),
            'variant', 'Exact bounded Slay LA8 PNG required')
    pieces, position = [], 8
    while position < len(raw):
        require(len(pieces) < 8192 and position + 12 <= len(raw), 'bounds', 'PNG chunks exceed limits')
        size, kind = struct.unpack_from('>I4s', raw, position)
        end = position + 12 + size
        require(end <= len(raw), 'bounds', 'PNG chunk exceeds its input')
        body = raw[position+8:end-4]
        crc = zlib.crc32(body, zlib.crc32(kind))
        require(crc == struct.unpack_from('>I', raw, end-4)[0], 'checksum', 'PNG chunk CRC differs')
        pieces.append((kind, body, raw[position:end]))
        position = end
        if kind == b'IEND':
            break
    metadata = FIXED_ANCILLARY if native_metadata else ()
    codes = tuple(row[0] for row in pieces)
    prefix = (b'IHDR', *(kind for kind, _ in metadata))
    require(codes[:len(prefix)] == prefix and position == len(raw) and codes[-1:] == (b'IEND',)
            and len(codes) > len(prefix)+1 and set(codes[len(prefix):-1]) == {b'IDAT'}
            and pieces[0][1] == NATIVE_HEADER and not pieces[-1][1],
            'variant', 'PNG color type, geometry, or original chunk topology differs')
    for (_, pin), (_, body, _) in zip(metadata, pieces[1:len(prefix)], strict=True):
        require(sha256(body).hexdigest() == pin, 'variant', 'PNG ancillary metadata differs')
    return tuple(pieces)


def check_scanlines(pieces, check):
    decoder, n = zlib.decompressobj(), 0
    try:
        for kind, body, _ in pieces:
            if kind != b'IDAT':
                continue
            for offset in range(0, len(body), 65_536):
                pending = body[offset:offset+65_536]
                while pending:
                    check()
                    length = len(pending)
                    buffer = decoder.decompress(pending, min(65_536, NATIVE_FILTERED_BYTES-n+1))
                    pending = decoder.unconsumed_tail
                    require(not decoder.unused_data and len(buffer)+n <= NATIVE_FILTERED_BYTES
                            and (bool(buffer) or len(pending) < length),
                            'bounds', 'Deflate exceeds the exact LA8 rows')
                    require(all(value <= 4 for value in buffer[(-n)%NATIVE_STRIDE::NATIVE_STRIDE]),
                            'filter', 'PNG contains an invalid row filter')
                    n += len(buffer)
    except zlib.error as error:
        raise GameAssetError('image', 'PNG compressed stream or checksum is invalid') from error
    require(decoder.eof and not decoder.unconsumed_tail and not decoder.unused_data
            and n == NATIVE_FILTERED_BYTES, 'bounds', 'PNG has incomplete native rows')


@contextmanager
def opened(pieces, check):
    check_scanlines(pieces, check)
    # Decode only image chunks. Preserve metadata bytes separately for reconstruction.
    clean = PNG_SIGNATURE + b''.join(encoded for kind, _, encoded in pieces if kind in
                                     (b'IHDR', b'IDAT', b'IEND'))
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', Image.DecompressionBombWarning)
            with Image.open(BytesIO(clean)) as image:
                require(image.size == (WIDTH, HEIGHT) and image.mode == 'LA',
                        'image', 'Native LA8 decoder dimensions differ')
                image.load()
                yield image
    except (OSError, Image.DecompressionBombError) as error:
        raise GameAssetError('image', 'Native LA8 atlas could not be decoded') from error


@dataclass(frozen=True, slots=True)
class Snapshot:
    source_sha: str
    frame_pins: tuple


def capture(document):
    require(type(document) is ImageDocument and document.codec_id == CODEC_ID
            and type(document.api_version) is int and document.api_version == 1
            and type(document.state) is Snapshot and type(document.frames) is tuple
            and len(document.frames) == len(LAYOUT) and type(document.raw) is bytes
            and 0 < len(document.raw) <= MAX_NATIVE, 'snapshot', 'Original LA8 tile snapshot required')
    frames = []
    for frame, (key, _, _, width, height) in zip(document.frames, LAYOUT, strict=True):
        require(type(frame) is ImageFrame and frame.frame_id == key and frame.state is None
                and (frame.width, frame.height) == (width, height) and type(frame.png) is bytes
                and len(frame.png) <= 32*1024**2, 'snapshot', 'LA8 tile snapshot changed')
        frames.append(sha256(frame.png).hexdigest())
    evidence = Snapshot(sha256(document.raw).hexdigest(), tuple(frames))
    require(evidence == document.state, 'snapshot', 'LA8 tile snapshot digest differs')
    return evidence


def gray_alpha(rgba):
    red, green, blue = rgba[0::4], rgba[1::4], rgba[2::4]
    require(red == green == blue, 'nonrepresentable', 'This LA8 atlas cannot store chromatic RGB')
    result = bytearray(len(rgba)//2)
    result[0::2], result[1::2] = red, rgba[3::4]
    return bytes(result)


class SlayWideAtlas:
    api_version = 1
    version = '1.0.0'
    codec_id = CODEC_ID
    can_write = True
    parallel_decode = False

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    def validate_config(self, config):
        require(isinstance(config, Mapping) and dict(config) == CONFIG, 'config', 'Select exact Slay LA8 codec')

    def decode(self, raw, config):
        self.validate_config(config)
        pieces = envelope(raw, native_metadata=True)
        frames, total = [], 0
        with opened(pieces, self.check) as native:
            for key, x, y, width, height in LAYOUT:
                self.check()
                with native.crop((x,y,x+width,y+height)) as tile, tile.convert('RGBA') as rgba:
                    png = encode_rgba_png(width, height, rgba.tobytes())
                total += len(png)
                require(total <= MAX_VIEW_BYTES, 'limit', 'LA8 tile previews exceed the host budget')
                frames.append(ImageFrame(key, png, width, height))
        state = Snapshot(sha256(raw).hexdigest(), tuple(sha256(frame.png).hexdigest() for frame in frames))
        return ImageDocument(CODEC_ID, raw, tuple(frames), state)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        frozen = capture(document)
        raw, frames = document.raw, document.frames
        require(isinstance(replacements, Mapping), 'contract', 'LA8 targets require a bounded frame mapping')
        tiles, total = {}, 0
        known = {frame.frame_id: frame for frame in frames}
        for ordinal, (key, png) in enumerate(replacements.items()):
            require(ordinal < len(known) and type(key) is str and key in known and key not in tiles,
                    'unknown_frame', 'Select each original LA8 tile at most once')
            require(type(png) is bytes and 33 <= len(png) <= 32*1024**2, 'limit', 'Bounded PNG tile required')
            total += len(png)
            require(total <= MAX_VIEW_BYTES, 'limit', 'PNG tile targets exceed the aggregate budget')
            frame = known[key]
            width, height, pixels = decode_png_rgba(png)
            require((width, height) == (frame.width, frame.height), 'dimensions', 'LA8 tile dimensions differ')
            tiles[key] = gray_alpha(pixels)
        require(capture(document) == frozen, 'snapshot', 'LA8 document changed during target capture')
        canonical = self.decode(raw, config)
        require(capture(canonical) == frozen, 'snapshot', 'LA8 source no longer matches its original tiles')
        originals = envelope(raw, native_metadata=True)
        if not tiles:
            return raw
        changed = False
        with opened(originals, self.check) as native:
            for key, x, y, width, height in LAYOUT:
                self.check()
                if key not in tiles:
                    continue
                with native.crop((x,y,x+width,y+height)) as old:
                    if old.tobytes() == tiles[key]:
                        continue
                with Image.frombytes('LA', (width,height), tiles[key]) as patch:
                    native.paste(patch, (x,y))
                changed = True
            if not changed:
                return raw
            with ImageOutputBuffer(MAX_NATIVE) as output:
                native.save(output, format='PNG', compress_level=3)
                generated = envelope(output.getvalue(), native_metadata=False)
        encoded = PNG_SIGNATURE + b''.join(
            [row[2] for row in originals[:1+len(FIXED_ANCILLARY)]]
            + [row[2] for row in generated[1:-1]]
            + [originals[-1][2]]
        )
        fresh = self.decode(encoded, config)
        for prior, updated in zip(frames, fresh.frames, strict=True):
            self.check()
            if prior.frame_id in tiles:
                rendered = gray_alpha(decode_png_rgba(updated.png)[2])
                require(rendered == tiles[prior.frame_id], 'verify', 'LA8 target tile pixels differ')
            else:
                require(updated.png == prior.png, 'verify', 'Untouched LA8 tile pixels differ')
        require(capture(document) == frozen, 'snapshot', 'LA8 source changed before export')
        return encoded
