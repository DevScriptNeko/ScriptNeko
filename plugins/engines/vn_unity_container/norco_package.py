"""Combine one physical NORCO asset set's English table copies and textures.

SPDX-License-Identifier: GPL-3.0-only
"""
from contextlib import nullcontext
from dataclasses import dataclass
from io import BytesIO

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError, NativePackageContext
from .archive import _aliases, _size, _write
from .coffee2_stream_package import SelectedTextTexturePackage, TextRecord
from .corpse_factory_texture import CorpseFactoryTextureLayout, CorpseFactoryBc1, CorpseFactoryBc3, CorpseFactoryBc7
from .freeze import configuration, mapping
from .naninovel_texture import NaninovelBlockTexture
from .norco_yarn import CONFIG, UNITY, NorcoYarn
from .snapshot import same
from .yarn_bundle import MAX_TOTAL, pack, unpack


class NorcoLayout(CorpseFactoryTextureLayout):
    unity_version = UNITY


class NorcoBc1(NorcoLayout, CorpseFactoryBc1):
    codec_id, variant = 'vn_unity_container:norco-bc1', 'norco-texture2d-bc1-palette-v1'


class NorcoBc3(NorcoLayout, CorpseFactoryBc3):
    codec_id, variant = 'vn_unity_container:norco-bc3', 'norco-texture2d-bc3-palette-v1'


class NorcoBc7(NorcoLayout, CorpseFactoryBc7):
    codec_id, variant = 'vn_unity_container:norco-bc7', 'norco-texture2d-bc7-exact-v1'


class NorcoInline(NorcoLayout, NaninovelBlockTexture):
    codec_id = 'vn_unity_container:norco-inline-raw'
    variant, family = 'norco-texture2d-raw-empty-stream-v1', 'raw'

    @staticmethod
    def validate_tail(tail):
        if len(tail) not in (16, 18) or any(tail):
            raise GameAssetError('variant', 'Expected the observed empty inline StreamingInfo')


class NorcoPhysical(NorcoLayout, SelectedTextTexturePackage):
    unity_versions = (UNITY,)

    @staticmethod
    def member_name(name, layout):
        if not layout.stream_path:
            return name.removesuffix('.texture2d') + '.inline.texture2d'
        return NorcoLayout.member_name(name, layout)

    def inline_tail(self, source, offset, count):
        if count not in (16, 18):
            return None
        tail = self.serialized.read(source, offset, count)
        return None if any(tail) else tail


MEMBER = 'english-yarn'


@dataclass(frozen=True)
class State:
    physical: ArchiveIndex
    bundle: bytes | None


class NorcoPackage:
    api_version, version, codec_id, can_write = 2, '1.0.0', 'vn_unity_container:norco-native', True
    batch_read_api_version = 1

    def __init__(self, cancellation=None):
        self.physical = NorcoPhysical(cancellation)
        self.format = NorcoYarn()

    def validate_config(self, config):
        self.physical.validate_config(config)

    def validate_context(self, config, *, context):
        self.physical.validate_context(config, context=context)
        if config['text_members'] and context.source_locale not in ('en', 'en-US'):
            raise GameAssetError('locale', 'Select English as the NORCO source language')

    def inspect(self, sources, config, *, context):
        try:
            config, sources = configuration(config), mapping(sources, 17)
        except ValueError as error:
            raise GameAssetError('mapping', 'Invalid NORCO package input') from error
        self.validate_context(config, context=context)
        index = self.physical.inspect(sources, config, context=context)
        texts, images = [], []
        for member in index.members:
            if type(member.state) is TextRecord:
                entry = member.state
                texts.append((member.key, self.physical.serialized.read(
                    sources[entry.asset_file], entry.offset, member.size)))
            else:
                images.append(member)
        bundle = pack(tuple(texts)) if texts else None
        if bundle:
            self.format.parse(bundle, CONFIG)
            images.append(ArchiveMember(MEMBER, 'dialogue/en-US.yarnbundle', len(bundle)))
        return ArchiveIndex(self.codec_id, tuple(images), State(index, bundle))

    def checked(self, sources, index, config, context):
        fresh = self.inspect(sources, config, context=context)
        if not same(index, fresh) or any(index.member(member.key) is not member for member in index.members):
            raise GameAssetError('conflict', 'NORCO native package changed')
        return fresh

    def read_members(self, sources, index, keys, open_output, config, *, context):
        try:
            config, sources = configuration(config), mapping(sources, 17)
        except ValueError as error:
            raise GameAssetError('mapping', 'Invalid NORCO package input') from error
        fresh = self.checked(sources, index, config, context)
        if (type(keys) is not tuple or len(keys) > len(fresh.members) or not callable(open_output)
                or any(type(key) is not str for key in keys) or len(set(keys)) != len(keys)):
            raise GameAssetError('contract', 'Select unique native NORCO package members')
        for key in keys:
            member = fresh.member(key)
            with open_output(key) as output:
                if any(_aliases(source, output) for source in sources.values()):
                    raise GameAssetError('stream', 'NORCO package outputs must be independent')
                if key == MEMBER:
                    _write(output, fresh.state.bundle)
                else:
                    self.physical.project(sources, member, output)
        self.checked(sources, index, config, context)

    def read_member(self, sources, index, member_key, output, config, *, context):
        self.read_members(sources, index, (member_key,), lambda _: nullcontext(output), config, context=context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        try:
            config = configuration(config)
            sources, outputs, replacements = mapping(sources, 17), mapping(outputs, 17), mapping(replacements)
        except ValueError as error:
            raise GameAssetError('mapping', 'Invalid NORCO rebuild input') from error
        fresh = self.checked(sources, index, config, context)
        for key in replacements:
            fresh.member(key)
        replacements = dict(replacements)
        if MEMBER in replacements:
            incoming = replacements.pop(MEMBER)
            if any(_aliases(incoming, stream) for stream in (*sources.values(), *outputs.values())):
                raise GameAssetError('stream', 'NORCO replacement must be independent')
            size = _size(incoming)
            if size > MAX_TOTAL:
                raise GameAssetError('limit', 'NORCO Yarn replacement exceeds the byte budget')
            after = self.physical.serialized.read(incoming, 0, size)
            if self.physical.serialized.read(incoming, 0, size) != after or _size(incoming) != size:
                raise GameAssetError('conflict', 'NORCO Yarn replacement changed during capture')
            before = fresh.state.bundle
            try:
                left, right = self.format.parse(before, CONFIG), self.format.parse(after, CONFIG)
                if tuple(u.key for u in left.units) != tuple(u.key for u in right.units):
                    raise FormatError('identity', 'NORCO replacement changed line IDs')
                changes = {old.key: new.source for old, new in zip(left.units, right.units, strict=True)
                           if old.source != new.source}
                if self.format.render(left, changes, CONFIG) != after:
                    raise FormatError('metadata', 'NORCO replacement changed protected native table bytes')
            except FormatError as error:
                raise GameAssetError('metadata', 'Invalid NORCO Yarn replacement') from error
            for (key, old), (_, new) in zip(unpack(before), unpack(after), strict=True):
                if old != new:
                    replacements[key] = BytesIO(new)
        self.physical.rebuild(sources, fresh.state.physical, replacements, outputs, config, context=context)


class NorcoStandalone:
    api_version, version, codec_id, can_write = 1, '1.0.0', 'vn_unity_container:norco-standalone', True
    batch_read_api_version = 1
    _context = NativePackageContext('en', 'und')

    def __init__(self, cancellation=None):
        self.package = NorcoPackage(cancellation)
        self.package.codec_id = self.codec_id

    def validate_config(self, config):
        self.package.validate_config(config)
        if config['resource_files']:
            raise GameAssetError('config', 'Standalone NORCO assets do not have a sidecar')

    def inspect(self, source, config):
        self.validate_config(config)
        return self.package.inspect({config['asset_file']: source}, config, context=self._context)

    def read_members(self, source, index, keys, open_output, config):
        self.validate_config(config)
        self.package.read_members({config['asset_file']: source}, index, keys, open_output, config, context=self._context)

    def read_member(self, source, index, member_key, output, config):
        self.read_members(source, index, (member_key,), lambda _: nullcontext(output), config)

    def rebuild(self, source, index, replacements, output, config):
        self.validate_config(config)
        name = config['asset_file']
        self.package.rebuild({name: source}, index, replacements, {name: output}, config, context=self._context)
