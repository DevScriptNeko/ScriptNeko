# SPDX-License-Identifier: GPL-3.0-only
"""Project linked event images as stable RGB canvases in the native archive."""
from collections import defaultdict
from collections.abc import Mapping
from contextlib import nullcontext
from dataclasses import dataclass
from io import BytesIO
from struct import Struct
from tempfile import SpooledTemporaryFile
from types import MappingProxyType

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, ImageDocument, ImageFrame
from scriptneko.sdk import decode_png_rgba, encode_rgba_png

from .eri_gamma import decoded_pixels, envelope
from .eri_link import EventLink, geometry, reference_name, transfer
from .noa import CHUNK, CONFIG, MAX_MEMBER, MAX_MEMBERS, NoaArchive, aliases, emit, length, read

ARCHIVE = 'vn_entis_plain:event-noa'
IMAGE = 'vn_entis_plain:event-rgb'
OPTIONS = {'variant': 'study-steady-event-linked-rgb-v1'}
VIEW = Struct('<8sII')
MAGIC = b'ERILINK\0'
DIMENSIONS = {(2010, 1170), (2160, 1320), (2010, 3520), (2010, 2520)}


def fail(code, message):
    raise GameAssetError(code, message)


def validate(config):
    if not isinstance(config, Mapping) or dict(config) != OPTIONS:
        fail('config', 'Select the exact Study Steady event image projection')


def rgb_view(width, height, pixels):
    if (width, height) not in DIMENSIONS or len(pixels) != width * height * 4:
        fail('geometry', 'Invalid event view canvas')
    rgb = bytearray(width * height * 3)
    for plane in range(3):
        rgb[plane::3] = pixels[plane::4]
    return VIEW.pack(MAGIC, width, height) + rgb


def rgba_view(raw):
    if type(raw) is not bytes or len(raw) < VIEW.size:
        fail('image', 'Expected an event view payload')
    magic, width, height = VIEW.unpack_from(raw)
    if magic != MAGIC or (width, height) not in DIMENSIONS or len(raw) != VIEW.size + width * height * 3:
        fail('geometry', 'Unexpected event view geometry')
    rgba = bytearray(width * height * 4)
    for plane in range(3):
        rgba[plane::4] = raw[VIEW.size + plane::3]
    rgba[3::4] = b'\xff' * (width * height)
    return width, height, bytes(rgba)


def replacement_bytes(stream, maximum):
    size = length(stream)
    if not 0 < size <= maximum:
        fail('limit', 'Event replacement exceeds its native byte bound')
    return b''.join(read(stream, offset, min(CHUNK, size - offset)) for offset in range(0, size, CHUNK))


class EventImage:
    codec_id = IMAGE
    version = '1.0.0'
    api_version = 1
    can_write = True
    parallel_decode = True
    validate_config = staticmethod(validate)

    def decode(self, raw, config):
        validate(config)
        w, h, rgba = rgba_view(raw)
        return ImageDocument(self.codec_id, raw, (ImageFrame('image', encode_rgba_png(w, h, rgba), w, h),))

    def encode(self, document, replacements, config):
        validate(config)
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping) or replacements.keys() - {'image'}:
            fail('snapshot', 'Expected an event view snapshot and a known replacement frame')
        w, h, original = rgba_view(document.raw)
        if self.decode(document.raw, config) != document:
            fail('snapshot', 'Event view was modified outside replacements')
        if 'image' not in replacements:
            return document.raw
        width, height, pixels = decode_png_rgba(replacements['image'])
        if (w, h) != (width, height) or pixels[3::4].count(255) != w*h:
            fail('geometry', 'Event variant requires the original opaque image geometry')
        return document.raw if pixels == original else rgb_view(w, h, pixels)


@dataclass(frozen=True)
class Link:
    base_key: str
    width: int
    height: int


class EventNoa:
    codec_id = ARCHIVE
    version = '1.0.0'
    api_version = 1
    batch_read_api_version = 1
    can_write = True
    validate_config = staticmethod(validate)

    def __init__(self, cancellation=None):
        self.archive = NoaArchive(cancellation)

    def native(self, source, member):
        with BytesIO() as raw:
            self.archive.extract(source, member, raw)
            return raw.getvalue()

    def inspect(self, source, config):
        validate(config)
        native = self.archive.inspect(source, CONFIG)
        by_name = {m.name: m for m in native.members}
        links, shapes = {}, {}
        for member in native.members:
            if not member.name.endswith('.eri'):
                fail('layout', 'Unexpected file in the event NOA carrier')
            raw = self.native(source, member)
            standard = envelope(raw, huffman=True, allow_reference=True)
            shapes[member.key] = geometry(standard)
            if b'reference-file' in raw[:standard.stream] or 'reference-file'.encode('utf-16le') in raw[:standard.stream]:
                base = by_name.get(reference_name(raw))
                width, height = standard.width, standard.height
                if base is None or (width, height) not in DIMENSIONS or standard.channels != 3:
                    fail('reference', 'Unqualified ERI base or dimensions')
                links[member.key] = Link(base.key, width, height)
        if not links or any(link.base_key in links or shapes[link.base_key] != shapes[key] for key, link in links.items()):
            fail('reference', 'Expected exact one-level ERI references')
        public = tuple(ArchiveMember(m.key, m.name, VIEW.size + links[m.key].width * links[m.key].height * 3)
                       if m.key in links else m for m in native.members)
        return ArchiveIndex(ARCHIVE, public, (native, MappingProxyType(links)))

    def read_members(self, source, index, keys, open_output, config):
        validate(config)
        if (type(index) is not ArchiveIndex or index.codec_id != ARCHIVE or type(keys) is not tuple
                or len(keys) > MAX_MEMBERS or any(type(key) is not str for key in keys)
                or len(set(keys)) != len(keys) or not callable(open_output)):
            fail('contract', 'Expected an event index and distinct ordered member keys')
        original, links = index.state
        native = self.archive.checked(source, original, CONFIG)
        base_key, base_pixels = None, None
        for key in keys:
            self.archive.check()
            member = native.member(key)
            raw = self.native(source, member)
            if key in links:
                link = links[key]
                if base_key != link.base_key:
                    base = self.native(source, native.member(link.base_key))
                    base_pixels = decoded_pixels(base, envelope(base, huffman=True))
                    base_key = link.base_key
                pixels = decoded_pixels(raw, envelope(raw, huffman=True, allow_reference=True))
                raw = rgb_view(link.width, link.height, transfer(base_pixels, pixels, subtract=False))
            with open_output(key) as output:
                if aliases(source, output):
                    fail('stream', 'Event output aliases the source')
                for offset in range(0, len(raw), CHUNK):
                    self.archive.check()
                    emit(output, raw[offset:offset + CHUNK])

    def read_member(self, source, index, key, output, config):
        self.read_members(source, index, (key,), lambda _: nullcontext(output), config)

    def rebuild(self, source, index, replacements, output, config):
        validate(config)
        if (type(index) is not ArchiveIndex or index.codec_id != ARCHIVE or not isinstance(replacements, Mapping)
                or aliases(source, output) or any(aliases(source, stream) or aliases(output, stream)
                                                 for stream in replacements.values())):
            fail('contract', 'Expected independent native event streams and an event index')
        original, links = index.state
        native = self.archive.checked(source, original, CONFIG)
        changed = {key: stream for key, stream in replacements.items() if key not in links}
        retained = []
        affected = defaultdict(list)
        for key, link in links.items():
            if key in replacements or link.base_key in changed:
                affected[link.base_key].append(key)
        try:
            for base_key, members in affected.items():
                self.archive.check()
                base_member = native.member(base_key)
                base = self.native(source, base_member)
                layout = envelope(base, huffman=True)
                pixels = decoded_pixels(base, layout)
                updated = None
                new_base = changed.get(base_key)
                if new_base is not None:
                    new_base = replacement_bytes(new_base, MAX_MEMBER)
                    updated_layout = envelope(new_base, huffman=True)
                    updated = updated_layout, decoded_pixels(new_base, updated_layout)
                for key in members:
                    self.archive.check()
                    state = EventLink.with_base_pixels(self.native(source, native.member(key)), base_member.name, layout, pixels)
                    if key in replacements:
                        stream = replacements[key]
                        width, height, target = rgba_view(replacement_bytes(stream, index.member(key).size))
                        if (width, height) != (layout.width, layout.height):
                            fail('geometry', 'Edited ERI variant changed its native dimensions')
                    else:
                        target = state.pixels
                    stream = SpooledTemporaryFile(max_size=1024**2)
                    retained.append(stream)
                    stream.write(state.render_with_base_pixels(target, updated))
                    changed[key] = stream
            self.archive.rebuild(source, native, changed, output, CONFIG)
        finally:
            for stream in retained:
                stream.close()
