# SPDX-License-Identifier: GPL-3.0-only
"""Stream a packed font with one independently editable view per atlas page."""
from contextlib import nullcontext
from dataclasses import dataclass
from hashlib import sha256

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, ImageDocument, ImageFrame
from scriptneko.sdk import decode_png_rgba, encode_rgba_png

from .freeze import configuration, mapping
from .packedfont import PAIR, frame_name, stream_pages

OPTIONS = {'variant': 'zachtronics-packedfont-v9-atlas-parts'}
CHUNK = 65536
LIMIT = 192 * 1024**2


def fail(code, message):
    raise GameAssetError(code, message)


def validate(config):
    try:
        safe = configuration(config)
    except ValueError as error:
        raise GameAssetError('config', 'Invalid packed font page configuration') from error
    if safe != OPTIONS:
        fail('config', 'Select the packed font page archive layout')


def transfer(source, offset, size, output=None):
    result = sha256()
    source.seek(offset)
    while size:
        count = min(size, CHUNK)
        data = source.read(count)
        if type(data) is not bytes or len(data) != count:
            fail('stream', 'Packed font input changed while reading')
        result.update(data)
        if output is not None and output.write(data) != count:
            fail('stream', 'Incomplete packed font output')
        size -= count
    return result.digest()


@dataclass(frozen=True)
class Snapshot:
    length: int
    digest: bytes
    pages: tuple


class PackedFontArchive:
    api_version = batch_read_api_version = 1
    version = '1.0.0'
    codec_id = 'vn_zachtronics_text:packedfont-atlas'
    can_write = True
    validate_config = staticmethod(validate)

    def inspect(self, source, config):
        validate(config)
        length = source.seek(0, 2)
        if not 64 <= length <= LIMIT:
            fail('limit', 'Packed font size exceeds the qualified archive bound')
        before = transfer(source, 0, length)
        pages = stream_pages(source, length)
        if source.seek(0, 2) != length or transfer(source, 0, length) != before:
            fail('conflict', 'Packed font changed during inspection')
        members = tuple(ArchiveMember(frame_name(i), frame_name(i) + '.atlas', page.end - page.start + PAIR.size)
                        for i, page in enumerate(pages))
        return ArchiveIndex(self.codec_id, members, Snapshot(length, before, pages))

    def checked(self, source, index, config):
        fresh = self.inspect(source, config)
        if type(index) is not ArchiveIndex or index != fresh or index.state != fresh.state:
            fail('snapshot', 'Packed font layout or bytes changed')
        return fresh

    def read_members(self, source, index, keys, open_output, config):
        fresh = self.checked(source, index, config)
        if (type(keys) is not tuple or any(type(key) is not str for key in keys)
                or len(set(keys)) != len(keys) or not callable(open_output)):
            fail('contract', 'Expected ordered unique atlas pages')
        pages = dict(zip((member.key for member in fresh.members), fresh.state.pages, strict=True))
        for key in keys:
            member = fresh.member(key)
            page = pages[key]
            with open_output(key) as output:
                if source is output:
                    fail('stream', 'Packed font page output aliases its input')
                transfer(source, page.start - PAIR.size, member.size, output)
        self.checked(source, index, config)

    def read_member(self, source, index, key, output, config):
        self.read_members(source, index, (key,), lambda _: nullcontext(output), config)

    def rebuild(self, source, index, replacements, output, config):
        fresh = self.checked(source, index, config)
        try:
            changes = mapping(replacements, maximum=len(fresh.members))
        except ValueError as error:
            raise GameAssetError('mapping', 'Invalid packed font archive replacements') from error
        if source is output or output.seek(0, 2) or changes.keys() - {member.key for member in fresh.members}:
            fail('contract', 'Packed font rebuild requires independent streams and known pages')
        cursor = 0
        for member, page in zip(fresh.members, fresh.state.pages, strict=True):
            if member.key not in changes:
                continue
            changed = changes[member.key]
            if changed is source or changed is output or changed.seek(0, 2) != member.size:
                fail('geometry', 'Packed font replacement has the wrong size')
            changed.seek(0)
            if changed.read(PAIR.size) != PAIR.pack(page.width, page.height):
                fail('geometry', 'Packed font replacement has the wrong dimensions')
            transfer(source, cursor, page.start - cursor, output)
            transfer(changed, PAIR.size, member.size - PAIR.size, output)
            cursor = page.end
        transfer(source, cursor, fresh.state.length - cursor, output)
        self.checked(source, index, config)


class PackedFontPage:
    api_version = 1
    version = '1.0.0'
    codec_id = 'vn_zachtronics_text:packedfont-page'
    can_write = True
    parallel_decode = True
    validate_config = staticmethod(validate)

    def decode(self, raw, config):
        validate(config)
        if type(raw) is not bytes or len(raw) <= PAIR.size:
            fail('geometry', 'Expected a grayscale packed font page')
        width, height = PAIR.unpack_from(raw)
        pixels = raw[PAIR.size:]
        if not 1 <= width <= 2048 or not 1 <= height <= 2048 or len(pixels) != width * height:
            fail('geometry', 'Packed font page geometry does not match its pixels')
        rgba = bytearray(len(pixels) * 4)
        rgba[0::4] = rgba[1::4] = rgba[2::4] = pixels
        rgba[3::4] = b'\xff' * len(pixels)
        frame = ImageFrame('image', encode_rgba_png(width, height, bytes(rgba)), width, height)
        return ImageDocument(self.codec_id, raw, (frame,))

    def encode(self, document, replacements, config):
        validate(config)
        if type(document) is not ImageDocument or document != self.decode(document.raw, config):
            fail('snapshot', 'Packed font page snapshot changed')
        try:
            changes = mapping(replacements, maximum=1)
        except ValueError as error:
            raise GameAssetError('mapping', 'Invalid packed font page replacement') from error
        if not changes:
            return document.raw
        if changes.keys() != {'image'}:
            fail('unknown_frame', 'Packed font page has one editable frame')
        width, height, pixels = decode_png_rgba(changes['image'])
        gray = pixels[0::4]
        if (PAIR.pack(width, height) != document.raw[:PAIR.size] or gray != pixels[1::4]
                or gray != pixels[2::4] or pixels[3::4].count(255) != len(gray)):
            fail('geometry', 'Packed font pages require unchanged geometry and opaque grayscale pixels')
        return document.raw[:PAIR.size] + gray
