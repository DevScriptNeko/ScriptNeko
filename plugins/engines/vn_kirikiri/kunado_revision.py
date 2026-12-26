# SPDX-License-Identifier: GPL-3.0-only
"""Read just the append layout produced by the Kunado XP3 writer.

Only the original 8-byte index pointer is replaced in the stock prefix.
The active directory must describe exactly one contiguous append, with
no holes, unaccounted historical generations or relocated hidden files.
"""
from dataclasses import dataclass
from hashlib import sha256
import re

from scriptneko.sdk import GameAssetError, decode_png_rgba

from . import kunado_language_picker as picker
from .archive import CHAIN_VARIANT, MAX_ARCHIVE, MAX_MEMBER, _size
from .kunado_dictionary import MAX_BYTES
from .locale_xp3 import _Stock


SIZE = 2_140_255_315
POINTER = 23
DIGEST = 'db8ce0984a1e4302a87e5c78af61ad0e51165dc6568dac5a8b432afa974e8ced'
SIGNATURE = '2718c675f3c317dabc0c618f986206284745f00f6b708335c5472be0146702ba'
MARKER = (81920, bytes.fromhex('66dcecbeb7980746a877670f64deb0201f0bf78cc97d70b190e077927d0be0e0'))
NATIVE = {'variant': CHAIN_VARIANT}


def require(ok):
    if not ok:
        raise GameAssetError('integrity', 'Kunado export differs from its reviewed stock or editable fields')


def validate_config(allowed, config):
    token = config['revision']
    if (not allowed or type(token) is not str or not re.fullmatch('kunado-local-v1:[0-9a-f]{64}', token)
            or token.endswith(DIGEST) or config.get('archive_file') != 'data.xp3'
            or config.get('marker_file') != 'plugin/addFont.dll'):
        raise GameAssetError('config', 'Kunado local exports require exact input and marker names')


class _Slice:
    """Bounded view of one already-verified contiguous stored payload."""
    def __init__(self, stream, start, size, digest):
        self.stream, self.start, self.size, self.pos = stream, start, size, 0
        self.digest = digest

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        self.pos = (0, self.pos, self.size)[whence] + offset
        require(0 <= self.pos <= self.size)
        return self.pos

    def read(self, length):
        require(type(length) is int and length >= 0)
        self.stream.seek(self.start + self.pos)
        count = min(length, self.size - self.pos)
        data = self.stream.read(count)
        require(type(data) is bytes and len(data) <= count)
        self.pos += len(data)
        return data


@dataclass
class _Replay:
    source: object
    base: object
    pending: dict


def _stock(codec, source):
    stock = _Stock(source, SIZE, POINTER)
    digest = sha256()
    for block in codec._blocks(stock, 0, SIZE):
        digest.update(block)
    require(digest.hexdigest() == DIGEST)
    base = codec.inspect(stock, NATIVE)
    require(base.state.signature.hex() == SIGNATURE and not base.state.unknown)
    return stock, base


def _editors():
    from .kunado_chinese_text import SimplifiedChineseNativePackage, TraditionalChineseNativePackage
    from .kunado_named_display import NativeDisplayNamePackage

    return NativeDisplayNamePackage(), SimplifiedChineseNativePackage(), TraditionalChineseNativePackage()


def _allow(editors, name):
    from .kunado_display_tables import DisplayTable

    if name == picker.PATH:
        return (DisplayTable(), {'table': picker.TABLE}), None
    for editor in editors:
        text = editor.text_format(name)
        if text:
            return text, None
    image = editors[0].image_format(name)
    require(image is not None)
    return None, image


def verify(package, source, native, marker):
    """Prove the stock and every appended member before exposing any changed document."""
    codec = package.native
    state = native.state
    require(marker == MARKER and SIZE <= state.size <= MAX_ARCHIVE - MARKER[0]
            and not state.unknown and state.variant == CHAIN_VARIANT)
    stock, base = _stock(codec, source)
    previous = base.state
    replay = _Replay(stock, base, {})
    if state.size == SIZE:
        require(state.signature == previous.signature)
        return replay
    require(len(state.records) == len(previous.records) and len(state.blocks) == len(previous.blocks))
    cursor = SIZE
    editors = _editors()
    for member, old, new in zip(base.members, previous.records, state.records, strict=True):
        if new.raw == old.raw:
            continue
        codec._check()
        require(old.name == new.name and old.flags == new.flags == 0
                and tuple(c[0] for c in new.chunks) == tuple(c[0] for c in old.chunks)
                and tuple(c[0] for c in old.chunks) == (b'info', b'segm', b'adlr')
                and old.chunks[0][1][20:] == new.chunks[0][1][20:]
                and len(new.segments) == 1 and new.segments[0].method == 0
                and new.segments[0].offset == cursor and new.original == new.stored > 0
                and cursor + new.stored <= state.index_offset)
        text, image = _allow(editors, old.name)
        require(new.stored <= (MAX_BYTES if text else MAX_MEMBER))
        before = b''.join(codec._decoded_blocks(stock, old))
        after = b''.join(codec._decoded_blocks(source, new))
        require(before != after)
        if text:
            package.text_edit(before, after, *text)
        else:
            package.image_edit(before, after, *image)
        replay.pending[member.key] = _Slice(source, cursor, new.stored, sha256(after).digest())
        cursor += new.stored
    require(SIZE < cursor == state.index_offset)
    for old, new in zip(previous.blocks, state.blocks, strict=True):
        require(new.offset == cursor and new.flag == old.flag and len(new.chunks) == len(old.chunks))
        cursor = new.end
    require(cursor == state.size)
    codec._checked(source, native, NATIVE)
    return replay


def canonical(package, replay, key, candidate, text, image):
    """Handle exact reverts and recover original literal spelling or image encoding."""
    record = replay.base.member(key).state
    original = b''.join(package.native._decoded_blocks(replay.source, record))
    if candidate == original:
        return original
    current = replay.pending.get(key)
    if current is None:
        before = original
    else:
        before = package.native._read(current, 0, current.size)
    if candidate == before:
        return before
    if text:
        formatter, config = text
        package.text_edit(before, candidate, *text)
        if current is None:
            return candidate
        pristine, edited = (formatter.parse(raw, config) for raw in (original, candidate))
        require([u.key for u in pristine.units] == [u.key for u in edited.units])
        changes = {a.key: b.source for a, b in zip(pristine.units, edited.units, strict=True) if a.source != b.source}
        return formatter.render(pristine, changes, config)
    package.image_edit(before, candidate, *image)
    if current is not None:
        codec, config = image
        pristine, edited = (codec.decode(raw, config) for raw in (original, candidate))
        frames = {b.frame_id: b.png for a, b in zip(pristine.frames, edited.frames, strict=True)
                  if decode_png_rgba(a.png) != decode_png_rgba(b.png)}
        return codec.encode(pristine, frames, config)
    return candidate


def rebuild(package, source, native, pinned, output, replay):
    codec = package.native
    if not pinned or all(_same(codec, source, native.member(key).state, stream)
                         for key, stream in pinned.items()):
        codec.rebuild(source, native, {}, output, NATIVE)
    else:
        # Keep prior changes to *all* slots, including picker captions. The
        # active package has already limited new edits to the selected rules.
        combined = {**replay.pending, **pinned}
        codec._rebuild(replay.source, replay.base, combined, output, NATIVE, MAX_ARCHIVE - MARKER[0])
    package.verify_inputs((stream, stream.size, stream.digest) for stream in replay.pending.values())
    _stock(codec, source)


def _same(codec, source, record, stream):
    return (_size(stream) == record.original
            and codec._read(stream, 0, record.original) == b''.join(codec._decoded_blocks(source, record)))
