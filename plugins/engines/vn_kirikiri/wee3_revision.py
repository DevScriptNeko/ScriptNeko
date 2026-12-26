# SPDX-License-Identifier: GPL-3.0-only
"""Checked WEE3 exports. Never make an earlier edit a new source of permissions."""
from collections.abc import Mapping
from hashlib import sha256

from scriptneko.sdk import RasterImageCodec, decode_png_rgba, encode_rgba_png

from . import wee3_menu, wee3_music
from .archive import _aliases, _empty_output, _fail, _size
from .locale_xp3 import _Stock
from .wee3_legacy_archive import INCOMPLETE_PNG
from .wee3_legacy_iend import LegacyWee3IendImage, VARIANT as IEND
from .wee3_legacy_scenario import LegacyWee3Scenario, CONTINUATIONS
from .wee3_legacy_tips import LegacyWee3Tips, CONFIG as TIPS


MENU = 'wee3-local-iend-menu-v1'
MUSIC = 'wee3-local-iend-menu-music-v1'
VARIANTS = (MENU, MUSIC)
SIZE = 1_805_628_836
POINTER = 23
SHA256 = '9587c61069ee4eee67791b9a525237e63aa3848da9ea550bd97e21d447bbb8e8'
SIGNATURE = '3bae5ee46d3c1b53ae886d1536173b53fad16120e80debd0fa590d7fae2a987a'
MAX_SIZE = 2 * 1024**3
STOCK_CONFIG = {'variant': wee3_music.ARCHIVE}


def _require(ok):
    if not ok:
        _fail('variant', 'Expected a WEE3 native export retaining its full original archive')


def _limit(name):
    if name == wee3_music.MEMBER:
        return wee3_music.LIMIT
    if name == wee3_menu.MEMBER:
        return wee3_menu.LIMIT
    if name == 'main/tipsdata.tjs':
        return 128 * 1024
    if name.endswith('.ks'):
        return 2 * 1024**2
    if name.endswith('.png'):
        return 32 * 1024**2
    return 0


def verified_png(image, config, original, edited):
    """Prove a direct pixel edit, or stock pixels restored after an edit.

    A second edit can restore the stock pixels but leave a freshly encoded
    native PNG. A direct no-op would retain the original PNG compression.
    Generate a one-pixel change, reverse it through the native writer and
    still require byte identity, including producer metadata and the trailer.
    """
    _require(len(edited.frames) == len(original.frames) == 1)
    frame = edited.frames[0]
    direct = image.encode(original, {frame.frame_id: frame.png}, config)
    if direct == edited.raw:
        return
    _require(direct == original.raw)
    width, height, rgba = decode_png_rgba(frame.png)
    changed = encode_rgba_png(width, height, bytes([rgba[0] ^ 1]) + rgba[1:])
    del rgba
    trial = image.encode(original, {frame.frame_id: changed}, config)
    _require(trial != original.raw)
    middle = image.decode(trial, config)
    _require(image.encode(middle, {frame.frame_id: frame.png}, config) == edited.raw)


def _check_edit(codec, stock, old, raw, *, allow_undo=False):
    name = old.name
    _require(0 < len(raw) <= _limit(name))
    before = b''.join(codec._decoded_blocks(stock, old))
    if raw == before:
        _require(allow_undo)
        return
    if name.endswith('.png'):
        # Match the stock geometry before allocating any raster for new data.
        _require(len(raw) >= 33 and raw[:24] == before[:24])
        if name == INCOMPLETE_PNG:
            image, config = LegacyWee3IendImage(), {'variant': IEND}
        else:
            image, config = RasterImageCodec('vn_kirikiri:png'), {'format': 'png'}
        original = image.decode(before, config)
        edited = image.decode(raw, config)
        verified_png(image, config, original, edited)
        return
    if name.endswith('.ks'):
        parser, config = LegacyWee3Scenario(), CONTINUATIONS
    else:
        config = {wee3_menu.MEMBER: wee3_menu.CONFIG, wee3_music.MEMBER: wee3_music.CONFIG,
                  'main/tipsdata.tjs': TIPS}[name]
        parser = LegacyWee3Tips()
    codec._verify_text(parser, config, before, raw, name)


def _records(codec, source, state, stock, base):
    """The writer retains all records in order, appending one raw span per edit."""
    _require(len(base.records) == len(state.records) and len(base.blocks) == len(state.blocks))
    cursor = SIZE
    pending = {}
    for ordinal, (old, new) in enumerate(zip(base.records, state.records, strict=True)):
        codec._check()
        if old.raw == new.raw:
            continue
        _require(old.name == new.name and old.flags == new.flags == 0
                 and 0 < new.original == new.stored <= _limit(old.name)
                 and tuple(c[0] for c in new.chunks) == tuple(c[0] for c in old.chunks)
                 and all(a[1][20:] == b[1][20:] for a, b in zip(old.chunks, new.chunks) if a[0] == b'info')
                 and len(new.segments) == 1 and new.segments[0].method == 0
                 and new.segments[0].offset == cursor and cursor + new.stored <= state.index_offset)
        raw = b''.join(codec._decoded_blocks(source, new))
        _check_edit(codec, stock, old, raw)
        pending[f'member-{ordinal:06d}'] = _Span(source, cursor, new.stored, sha256(raw).digest())
        cursor += new.stored
    _require(cursor > SIZE and cursor == state.index_offset)
    for old, new in zip(base.blocks, state.blocks, strict=True):
        _require(new.offset == cursor and new.flag == old.flag and len(new.chunks) == len(old.chunks))
        cursor = new.end
    _require(cursor == state.size)
    return pending


def verify(codec, source, index):
    state = index.state
    _require(SIZE <= state.size <= MAX_SIZE)
    stock = _Stock(source, SIZE, POINTER)
    base = codec.inspect(stock, STOCK_CONFIG)
    _require(base.state.signature.hex() == SIGNATURE)
    digest = sha256()
    for block in codec._blocks(stock, 0, SIZE):
        digest.update(block)
    _require(digest.hexdigest() == SHA256)
    if state.size == SIZE:
        # A complete undo can emit the original. Only the original detector
        # can issue a new stock plan, never the local detector.
        _require(state.signature.hex() == SIGNATURE)
        return stock, base, {}
    return stock, base, _records(codec, source, state, stock, base.state)


class _Span:
    """Seekable non-owning slice, checked again at each full writer pass."""
    def __init__(self, stream, offset, length, digest):
        self.stream, self.start, self.size, self.digest = stream, offset, length, digest
        self.pos = self.hashed = 0
        self.hasher = sha256()

    def tell(self):
        return self.pos

    def seek(self, pos, whence=0):
        self.pos = (0, self.pos, self.size)[whence] + pos
        _require(0 <= self.pos <= self.size)
        return self.pos

    def read(self, n):
        if self.pos == 0:
            self.hasher, self.hashed = sha256(), 0
        _require(self.hashed == self.pos and 0 < n <= self.size - self.pos)
        self.stream.seek(self.start + self.pos)
        raw = self.stream.read(n)
        _require(type(raw) is bytes and 0 < len(raw) <= n)
        self.hasher.update(raw)
        self.pos += len(raw)
        self.hashed = self.pos
        if self.pos == self.size:
            _require(self.hasher.digest() == self.digest)
        return raw


class _VerifiedOutput:
    """Check that the stock body emitted during the writer pass still matches."""
    def __init__(self, output):
        self.output = output
        self.digest = sha256()
        self.pos = 0

    def seek(self, pos, whence=0):
        return self.output.seek(pos, whence)

    def tell(self):
        return self.output.tell()

    def write(self, data):
        lo, hi = self.pos, self.pos + len(data)
        _require(lo == self.tell() and hi <= MAX_SIZE)
        if lo < SIZE:
            body = data[:SIZE-lo]
            left, right = max(lo, 11), min(hi, 19)
            if right > left:
                body = body[:left-lo] + POINTER.to_bytes(8, 'little')[left-11:right-11] + body[right-lo:]
            self.digest.update(body)
        self.pos = hi
        return self.output.write(data)


def rebuild(codec, writer, source, index, replacements, output, config):
    """Fold old and new edits into one stock-based export, retaining hidden CSV."""
    proof = codec._checked(source, index, config)
    _empty_output(source, output)
    _require(isinstance(replacements, Mapping))
    stock, base, pending = verify(codec, source, codec._index_from_facts(proof))
    changed = False
    seen = set()
    for key in replacements:
        member = codec._selected_record(proof, key)
        _require(key not in seen)
        seen.add(key)
        stream = replacements[key]
        _require(not _aliases(source, stream) and not _aliases(output, stream))
        size = _size(stream)
        _require(0 < size <= _limit(member.name))
        raw = codec._read(stream, 0, size)
        if raw == b''.join(codec._decoded_blocks(source, member)):
            continue
        _check_edit(codec, stock, base.member(key).state, raw, allow_undo=True)
        pending[key] = _Span(stream, 0, size, sha256(raw).digest())
        changed = True
    codec._checked(source, index, config)
    verified = _VerifiedOutput(output)
    if changed:
        # Upper bound on the compressed stock index and its two headers.
        if SIZE + sum(span.size for span in pending.values()) + 1024**2 > MAX_SIZE:
            _fail('limit', 'Revised WEE3 archive would exceed its local import budget')
        writer(stock, base, pending, verified, STOCK_CONFIG)
    else:
        writer(source, index, {}, verified, config)
    _require(verified.pos >= SIZE and verified.digest.hexdigest() == SHA256)
    codec._checked(source, index, config)
