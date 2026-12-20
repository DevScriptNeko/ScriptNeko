# SPDX-License-Identifier: GPL-3.0-only
"""Bounded Circus script and inline RGB/RGBA projection for Unity5 CABs."""

from collections.abc import Mapping
from contextlib import ExitStack, nullcontext
from dataclasses import dataclass
from io import BytesIO
from tempfile import SpooledTemporaryFile

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError

from . import circus_text
from .archive import _aliases, _size, _write
from .bundle_textures import NodeStream, RangeReader
from .circus_storage import CircusBundle, Patch
from .exact_textures import ExactTextureCodec, describe
from .serialized import SerializedArchiveCodec, VARIANT as SERIALIZED
from .freeze import configuration as freeze, mapping as freeze_mapping


ARCHIVE = 'vn_unity_container:circus-native'
VARIANT = 'circus-unity55-single-cab-v1'
SERIAL_CONFIG = {'variant': SERIALIZED, 'unity_version': '5.5.0f3'}
DOC_CONFIG = {'variant': circus_text.VARIANT}
UNITY = '5.5.0f3'
TEX_PREFIX_LIMIT = 73728


@dataclass(frozen=True)
class Asset:
    start: int
    layout: object | None


@dataclass(frozen=True)
class Snapshot:
    outer: ArchiveIndex
    inner: ArchiveIndex
    projection: str


def fail(code, message):
    raise GameAssetError(code, message)


class CircusNativeArchive:
    api_version, version, can_write = 1, '1.0.0', True
    batch_read_api_version = 1
    codec_id = ARCHIVE
    variant = VARIANT
    dialogue_codec = circus_text.CircusMessageCodec

    def __init__(self, cancellation=None):
        self.outer = CircusBundle(cancellation)
        self.inner = SerializedArchiveCodec(cancellation)

    @classmethod
    def validate_config(cls, config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'projection'}
                or config.get('variant') != cls.variant or config['projection'] not in ('dialogue', 'graphics')):
            fail('config', 'Select the exact Circus CAB projection')

    def node(self, source, outer):
        return NodeStream(RangeReader(source, self.outer, outer), outer.state.nodes[0])

    def inspect(self, source, config):
        self.validate_config(config)
        outer = self.outer.inspect(source)
        node = self.node(source, outer)
        inner = self.inner.inspect(node, SERIAL_CONFIG)
        if inner.state.format != 17 or inner.state.target != 5:
            fail('variant', 'Circus requires a Windows SerializedFile v17 CAB')
        assets = []
        projection = config['projection']
        for member in inner.members:
            self.outer._check()
            row = member.state
            start = inner.state.data_offset + row.relative_offset
            if projection == 'graphics' and row.class_id == 28:
                prefix = self.inner.read(node, start, min(member.size, TEX_PREFIX_LIMIT))
                layout = describe(prefix, UNITY, member.size)
                if (layout.stream_path or layout.native_format not in (3, 4)
                        or self.inner.read(node, start + layout.pixel_offset + layout.byte_count, 12) != bytes(12)):
                    fail('variant', 'Circus requires exact native inline RGB24/RGBA32 textures')
                assets.append(ArchiveMember(member.key, member.name, member.size, Asset(start, layout)))
            elif projection == 'dialogue' and row.class_id == 49:
                raw = self.inner.read(node, start, member.size)
                try:
                    text_asset = circus_text.textasset(raw)
                    if not text_asset.payload.startswith(circus_text.SIGNATURE):
                        continue
                    script = circus_text.parse_payload(text_asset.payload)
                    if not next(circus_text.messages(script, additional_output=self.dialogue_codec.additional_output), None):
                        continue
                except FormatError as error:
                    raise GameAssetError(error.code, 'Circus script object is outside its exact layout', member.name) from error
                assets.append(ArchiveMember(member.key, member.name, member.size, Asset(start, None)))
        if not assets:
            fail('variant', 'Circus CAB has no native objects in the selected projection')
        return ArchiveIndex(self.codec_id, tuple(assets), Snapshot(outer, inner, projection))

    def checked(self, source, index, config):
        self.validate_config(config)
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id or type(index.state) is not Snapshot
                or index.state.projection != config['projection']):
            fail('snapshot', 'Expected the original Circus asset index')
        snapshot = index.state
        state = snapshot.outer.state
        if (_size(source) != state.size or self.outer._read(source, 0, len(state.prefix)) != state.prefix
                or self.outer._read(source, state.metadata_offset, len(state.encoded_metadata)) != state.encoded_metadata):
            fail('conflict', 'Circus native source no longer matches the original metadata')
        return snapshot

    def read_member(self, source, index, key, output, config):
        self.read_members(source, index, (key,), lambda _: nullcontext(output), config)

    def read_members(self, source, index, keys, open_output, config):
        snapshot = self.checked(source, index, config)
        node = self.node(source, snapshot.outer)
        for key in keys:
            member = index.member(key)
            with open_output(key) as output:
                if _aliases(source, output):
                    fail('stream', 'Circus member output aliases its original source')
                for data in self.inner.blocks(node, member.state.start, member.size):
                    _write(output, data)
        self.checked(source, index, config)

    @classmethod
    def validate_dialogue(cls, before, after):
        codec = cls.dialogue_codec()
        config = {'variant': codec.variant}
        try:
            old = codec.parse(before, config)
            new = codec.parse(after, config)
            if tuple((u.key, u.speaker) for u in old.units) != tuple((u.key, u.speaker) for u in new.units):
                fail('metadata', 'Circus edit changed its authored call or speaker identity')
            wanted = {a.key: b.source for a, b in zip(old.units, new.units, strict=True) if a.source != b.source}
            if codec.render(old, wanted, config) != after:
                fail('metadata', 'Circus replacement changed data outside its selected dialogue operands')
        except FormatError as error:
            raise GameAssetError(error.code, 'Invalid Circus native dialogue replacement') from error

    def rebuild(self, source, index, replacements, output, config):
        try:
            config, replacements = freeze(config), freeze_mapping(replacements)
        except ValueError as error:
            raise GameAssetError('mapping', 'Circus native replacement inputs cannot be captured') from error
        snapshot = self.checked(source, index, config)
        self.outer._output(source, output)
        if not replacements:
            self.outer.rebuild_blocks(source, snapshot.outer.state, (), output)
            return
        fresh = self.inspect(source, config)
        if (fresh != index or fresh.state.outer.state != snapshot.outer.state or fresh.state.inner.state != snapshot.inner.state
                or any(a.state != b.state for a, b in zip(fresh.members, index.members, strict=True))):
            fail('conflict', 'Circus native index changed before export')
        node = self.node(source, snapshot.outer)
        with ExitStack() as stack:
            patches, scripts = [], {}
            for key, incoming in replacements.items():
                self.outer._check()
                if _aliases(source, incoming) or _aliases(output, incoming):
                    fail('stream', 'Circus replacements must be separate native streams')
                member = fresh.member(key)
                amount = _size(incoming)
                position, layout = member.state.start, member.state.layout
                if layout is None:
                    if not 0 < amount <= circus_text.MAXIMUM:
                        fail('limit', 'Circus replacement script exceeds its explicit byte bound')
                    before, after = self.inner.read(node, position, member.size), self.inner.read(incoming, 0, amount)
                    self.validate_dialogue(before, after)
                    scripts[key] = BytesIO(after)
                    continue
                if amount != member.size:
                    fail('geometry', 'Circus texture replacement changes its original native extent')
                prefix = self.inner.read(incoming, 0, layout.pixel_offset)
                tail = self.inner.read(incoming, amount - 12, 12)
                if prefix != layout.prefix or tail != bytes(12):
                    fail('metadata', 'Circus texture replacement changes opaque native metadata')
                spool = stack.enter_context(SpooledTemporaryFile(max_size=1024**2))
                for data in self.inner.blocks(incoming, layout.pixel_offset, layout.byte_count):
                    _write(spool, data)
                start = position + layout.pixel_offset
                patches.append(Patch(start, start + layout.byte_count, spool, 0))
            if scripts:
                changed = stack.enter_context(SpooledTemporaryFile(max_size=1024**2))
                self.inner.rebuild(node, snapshot.inner, scripts, changed, SERIAL_CONFIG)
                self.outer.rebuild_blocks(source, snapshot.outer.state, (), output, new_node=changed)
            else:
                self.outer.rebuild_blocks(source, snapshot.outer.state, tuple(sorted(patches, key=lambda p: p.start)), output)
        self.checked(source, index, config)


class CircusOutputArchive(CircusNativeArchive):
    codec_id = 'vn_unity_container:circus-output-native'
    variant = 'circus-unity55-output-message-cab-v1'
    dialogue_codec = circus_text.CircusOutputMessageCodec


class CircusInlineImage(ExactTextureCodec):
    codec_id = 'vn_unity_container:circus-inline-rgb'
    version = '1.0.0'
    family = 'raw'

    def validated_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT, 'unity_version': UNITY}:
            fail('config', 'Select the exact Circus inline RGB/RGBA codec')
        return dict(config)

    def accepts_format(self, native_format):
        return native_format in (3, 4)
