"""Explicit locale-gated Unity TextAsset package; original marker passthrough.

This codec admits only recipe-pinned members whose native TextAsset names have
the selected locale suffix. It never infers language from dialogue text.
SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import re
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, NativeFile, NativePackageContext
from scriptneko.sdk import native_context_to_dict
from .archive import _aliases, _size, _write
from .freeze import configuration as capture_config, mapping as capture_map
from .serialized import SerializedArchiveCodec, VARIANT as SERIALIZED
from .simple_textasset import decode
from .snapshot import same
from .yarn_textasset import YarnTextAsset, VARIANT as YARN

VARIANT = 'serialized-yarn-en-us-gated-v1'
MAX_MARKER, MAX_SELECTED, MAX_BODY = 8 * 1024**2, 128, 2 * 1024**2
NAME = re.compile(r'class-49/path-[pn][0-9]{1,20}\.textasset\Z')


def fail(code, message):
    raise GameAssetError(code, message)


@dataclass(frozen=True)
class Snapshot:
    native_index: ArchiveIndex
    marker_size: int
    marker_digest: bytes
    member_digests: tuple
    source_locale: str
    target_locale: str


class LocaleSerializedPackage:
    api_version = 2
    codec_id = 'vn_unity_container:serialized-yarn-locale'
    version = '1.0.0'
    can_write = True

    def __init__(self, cancellation=None):
        self.native = SerializedArchiveCodec(cancellation)
        self.yarn = YarnTextAsset()

    @staticmethod
    def validate_config(config):
        try: config = capture_config(config)
        except ValueError as error: raise GameAssetError('config', 'Invalid locale package config') from error
        required = {'variant', 'unity_version', 'asset_file', 'marker_file', 'members'}
        if (not isinstance(config, Mapping) or set(config) != required or config['variant'] != VARIANT
                or config['unity_version'] != '2020.3.49f1'
                or type(config['asset_file']) is not str or type(config['marker_file']) is not str
                or config['asset_file'].casefold() == config['marker_file'].casefold()
                or type(config['members']) is not tuple or not 1 <= len(config['members']) <= MAX_SELECTED
                or any(type(name) is not str or NAME.fullmatch(name) is None for name in config['members'])
                or len(set(config['members'])) != len(config['members'])):
            fail('config', 'Pin the exact Unity variant, distinct native files and unique selected members')
        NativeFile(config['asset_file']); NativeFile(config['marker_file'])

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext:
            fail('context', 'A native package language context is required')
        data = native_context_to_dict(context)
        if data['source_locale'] not in ('en', 'en-US'):
            fail('context', 'This profile requires English as its source language')

    def inputs(self, sources, config, context):
        self.validate_context(config, context=context)
        if not isinstance(sources, Mapping) or set(sources) != {config['asset_file'], config['marker_file']}:
            fail('sources', 'Select the exact pinned SerializedFile and edition marker')
        if _aliases(sources[config['asset_file']], sources[config['marker_file']]):
            fail('stream', 'The native sources must be independent')

    def marker(self, stream):
        count = _size(stream)
        if not 0 <= count <= MAX_MARKER: fail('limit', 'Edition marker exceeds its byte limit')
        value = sha256()
        for chunk in self.native.blocks(stream, 0, count): value.update(chunk)
        if _size(stream) != count: fail('conflict', 'Edition marker size changed')
        return count, value.digest()

    def inspect(self, sources, config, *, context):
        try: config, sources = capture_config(config), capture_map(sources, 2)
        except ValueError as error: raise GameAssetError('mapping', 'Invalid locale package inputs') from error
        self.inputs(sources, config, context)
        language = native_context_to_dict(context)
        src = sources[config['asset_file']]
        native_cfg = {'variant': SERIALIZED, 'unity_version': config['unity_version']}
        index = self.native.inspect(src, native_cfg)
        by_name = {member.name: member for member in index.members}
        selected, digests = [], []
        for name in config['members']:
            member = by_name.get(name)
            if member is None or member.state.class_id != 49 or member.size > MAX_BODY:
                fail('variant', 'Selected TextAsset is absent or over budget')
            offset = index.state.data_offset + member.state.relative_offset
            raw = self.native.read(src, offset, member.size)
            try:
                textasset = decode(raw)
                length = struct.unpack_from('<i', textasset.prefix, 0)[0]
                label = textasset.prefix[4:4 + length].decode('utf8', 'strict')
                if not label.endswith('(en-US)'):
                    fail('context', 'Selected TextAsset does not have the pinned en-US label')
                self.yarn.parse(raw, {'variant': YARN, 'unity_version': config['unity_version']})
            except GameAssetError:
                raise
            except Exception as error:
                raise GameAssetError('variant', 'Selected TextAsset is not an admitted Yarn table') from error
            selected.append(ArchiveMember(member.key, member.name, member.size, member.state))
            digests.append((member.key, sha256(raw).digest()))
        marker_size, marker_digest = self.marker(sources[config['marker_file']])
        self.native.checked(src, index, native_cfg)
        for member, (_, expected) in zip(selected, digests, strict=True):
            offset = index.state.data_offset + member.state.relative_offset
            if sha256(self.native.read(src, offset, member.size)).digest() != expected:
                fail('conflict', 'Selected TextAsset changed during inspection')
        if self.marker(sources[config['marker_file']]) != (marker_size, marker_digest):
            fail('conflict', 'Edition marker changed during inspection')
        return ArchiveIndex(self.codec_id, tuple(selected), Snapshot(index, marker_size, marker_digest,
                            tuple(digests), language['source_locale'], language['target_locale']))

    def checked(self, sources, index, config, context):
        fresh = self.inspect(sources, config, context=context)
        if (type(index) is not ArchiveIndex or not same(index, fresh)
                or any(index._members_by_key.get(member.key) is not member for member in index.members)):
            fail('conflict', 'Locale package or context changed')
        return fresh

    def read_member(self, sources, index, member_key, output, config, *, context):
        try: config, sources = capture_config(config), capture_map(sources, 2)
        except ValueError as error: raise GameAssetError('mapping', 'Invalid locale package inputs') from error
        if type(member_key) is not str: fail('unknown_member', 'Member keys must be strings')
        fresh = self.checked(sources, index, config, context)
        member = fresh.member(member_key)
        if any(_aliases(stream, output) for stream in sources.values()):
            fail('stream', 'Output must be separate from native sources')
        buffer = BytesIO()
        self.native.read_member(sources[config['asset_file']], fresh.state.native_index, member.key, buffer,
                                {'variant': SERIALIZED, 'unity_version': config['unity_version']})
        raw = buffer.getvalue()
        if sha256(raw).digest() != dict(fresh.state.member_digests)[member.key]:
            fail('conflict', 'Selected TextAsset changed during read')
        _write(output, raw)
        self.checked(sources, index, config, context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        try:
            config, sources = capture_config(config), capture_map(sources, 2)
            replacements, outputs = capture_map(replacements, MAX_SELECTED), capture_map(outputs, 2)
        except ValueError as error: raise GameAssetError('mapping', 'Invalid locale package mappings') from error
        fresh = self.checked(sources, index, config, context)
        if set(outputs) != set(sources) or any(key not in {m.key for m in fresh.members} for key in replacements):
            fail('sources', 'Unknown output or TextAsset replacement')
        output_streams = list(outputs.values())
        if (any(_aliases(src, out) for src in sources.values() for out in output_streams)
                or _aliases(output_streams[0], output_streams[1])
                or any(_aliases(value, stream) for value in replacements.values() for stream in [*sources.values(), *output_streams])):
            fail('stream', 'Native inputs, replacements and outputs must be independent')
        if any(_size(output) != 0 for output in output_streams): fail('stream', 'Outputs must be empty')
        pinned = {}
        native_cfg = {'variant': SERIALIZED, 'unity_version': config['unity_version']}
        yarn_cfg = {'variant': YARN, 'unity_version': config['unity_version']}
        primary = sources[config['asset_file']]
        for key, incoming in replacements.items():
            member = fresh.member(key)
            count = _size(incoming)
            if count > MAX_BODY: fail('limit', 'TextAsset replacement exceeds its byte limit')
            raw = self.native.read(incoming, 0, count)
            if _size(incoming) != count or self.native.read(incoming, 0, count) != raw:
                fail('conflict', 'TextAsset replacement changed during capture')
            offset = fresh.state.native_index.state.data_offset + member.state.relative_offset
            original = self.native.read(primary, offset, member.size)
            try:
                base, proposed = self.yarn.parse(original, yarn_cfg), self.yarn.parse(raw, yarn_cfg)
                if tuple(unit.key for unit in base.units) != tuple(unit.key for unit in proposed.units):
                    fail('variant', 'Replacement changed the admitted line identities')
                changes = {left.key: right.source for left, right in zip(base.units, proposed.units, strict=True)
                           if left.source != right.source}
                if self.yarn.render(base, changes, yarn_cfg) != raw:
                    fail('variant', 'Replacement changed a protected field or noncanonical byte')
            except GameAssetError:
                raise
            except Exception as error:
                raise GameAssetError('variant', 'Replacement is not a safe edit of the selected table') from error
            pinned[key] = (incoming, count, sha256(raw).digest(), BytesIO(raw))
        self.checked(sources, index, config, context)
        self.native.rebuild(primary, fresh.state.native_index, {key: value[3] for key, value in pinned.items()},
                            outputs[config['asset_file']],
                            native_cfg)
        marker = sources[config['marker_file']]
        for block in self.native.blocks(marker, 0, fresh.state.marker_size): _write(outputs[config['marker_file']], block)
        if self.marker(marker) != (fresh.state.marker_size, fresh.state.marker_digest):
            fail('conflict', 'Edition marker changed during output')
        for incoming, count, expected, _ in pinned.values():
            if _size(incoming) != count or sha256(self.native.read(incoming, 0, count)).digest() != expected:
                fail('conflict', 'TextAsset replacement changed during output')
        self.checked(sources, index, config, context)
