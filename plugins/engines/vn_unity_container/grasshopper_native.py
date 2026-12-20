# SPDX-License-Identifier: GPL-3.0-only
"""Pinned Grasshopper Unity5 TextAsset and Texture2D resource group."""
from collections.abc import Mapping
from dataclasses import replace
from pathlib import PurePosixPath
import re
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, NativeFile
from . import v15_wire
from .archive import _size
from .coffee2_stream_package import SelectedTextTexturePackage, TextRecord
from .freeze import configuration as capture_configuration
from .grasshopper_message import FIELDS, decode_native, locale_envelope
from .grasshopper_texture import SUFFIXES, VERSIONS, describe
from .serialized import ObjectRecord, SerializedArchiveCodec, Snapshot, VARIANT as SERIALIZED

PACKAGE = 'vn_unity_container:grasshopper-5x-native'
VARIANT = 'grasshopper-unity5-texture-message-preserve-v1'
V15_VARIANT = 'grasshopper-v15-541p4-resources-v1'
MAX_PREFIX = 2 * 1024**2
MAX_OBJECTS = 25000


def fail(code, message):
    raise GameAssetError(code, message)


class GrasshopperSerialized(SerializedArchiveCodec):
    codec_id = 'vn_unity_container:grasshopper-serialized'

    def inspect(self, source, config):
        try:
            config = capture_configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Grasshopper SerializedFile configuration cannot be captured') from error
        if config.get('variant') == SERIALIZED and config.get('unity_version') == '5.6.4p4':
            return super().inspect(source, config)
        if dict(config) != {'variant': V15_VARIANT, 'unity_version': '5.4.1p4'}:
            fail('config', 'Select the exact Grasshopper Unity5 native archive revision')
        self.check()
        length = _size(source)
        if not 20 <= length <= 0xFFFFFFFF:
            fail('limit', 'Grasshopper v15 archive exceeds its native length field')
        initial = self.read(source, 0, 20)
        metadata, declared, version, start = struct.unpack_from('>4I', initial)
        if version != 15 or length != declared or not 20 + metadata <= start <= min(length, MAX_PREFIX):
            fail('variant', 'Grasshopper v15 resources header does not match its physical extent')
        prefix = self.read(source, 0, start)
        try:
            facts = v15_wire.parse(prefix, {'metadata_size': metadata, 'physical_bytes': length, 'data_offset': start},
                                   prefix_limit=MAX_PREFIX, object_limit=MAX_OBJECTS)
        except v15_wire.Refusal as error:
            raise GameAssetError(error.code, 'Grasshopper v15 resources metadata is outside its bounded shape') from error
        if facts['exact_unity_label'] != '5.4.1p4' or facts['target'] != 5 or facts['type_trees_enabled']:
            fail('variant', 'Grasshopper v15 requires its exact Windows player metadata label')
        records = []
        for ordinal, path, class_id, type_id, relative, size, _, _, offset_field, size_field in facts['all_numeric_object_rows']:
            self.check()
            if type_id < 0 and class_id in (28, 49):
                fail('variant', 'An opaque v15 script type cannot be projected as a native resource')
            records.append(ObjectRecord(ordinal, path, class_id, type_id, relative, size, offset_field, size_field))
        members = tuple(ArchiveMember(f'object-{row.ordinal:06d}', self.name(row), row.size, row) for row in records)
        snapshot = Snapshot(length, 15, '5.4.1p4', 5, start, 20, prefix[20:20 + metadata], prefix, tuple(records))
        return ArchiveIndex(self.codec_id, members, snapshot)


class GrasshopperPackage(SelectedTextTexturePackage):
    codec_id = PACKAGE
    unity_versions = VERSIONS
    offset_format = 'I'

    def __init__(self, cancellation=None):
        self.serialized = GrasshopperSerialized(cancellation)

    def validate_context(self, config, *, context):
        super().validate_context(config, context=context)
        if context.source_locale not in FIELDS:
            fail('locale', 'Grasshopper requires an English or Japanese native source branch')

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'unity_version', 'asset_file', 'resource_files', 'text_members'}
                or config.get('variant') != VARIANT or config.get('unity_version') not in VERSIONS):
            fail('config', 'Select the exact Grasshopper Unity5 resource group')
        asset, sidecars, members = config['asset_file'], config['resource_files'], config['text_members']
        if (type(asset) is not str or PurePosixPath(asset).name != 'resources.assets'
                or type(sidecars) not in (tuple, list) or tuple(sidecars) != (asset + '.resS',)
                or type(members) not in (tuple, list) or not 1 <= len(members) <= 40
                or any(type(name) is not str or not name.startswith('class-49/') or not name.endswith('.textasset') for name in members)
                or len(members) != len(set(members))):
            fail('config', 'Grasshopper requires its paired sidecar and explicit message objects')
        NativeFile(asset)
        NativeFile(sidecars[0])

    @staticmethod
    def serialized_config(config):
        unity = config['unity_version']
        return {'variant': V15_VARIANT if unity == '5.4.1p4' else SERIALIZED, 'unity_version': unity}

    describe_texture = staticmethod(describe)
    decode_selected_text = staticmethod(decode_native)

    def inspect(self, sources, config, *, context):
        result = super().inspect(sources, config, context=context)
        envelope = locale_envelope(context.source_locale)
        members = tuple(replace(member, size=member.size + len(envelope),
                                state=replace(member.state, envelope=envelope))
                        if type(member.state) is TextRecord else member for member in result.members)
        return ArchiveIndex(self.codec_id, members, result.state)

    @staticmethod
    def member_name(name, layout):
        family = {10: '.bc1', 12: '.bc3', 25: '.bc7'}.get(layout.native_format, '.raw')
        return name.removesuffix('.texture2d') + family + '.texture2d'

    def inline_tail(self, source, offset, count):
        if count not in SUFFIXES:
            return None
        tail = self.serialized.read(source, offset, count)
        return None if any(tail) else tail


SCENE_VARIANT = 'grasshopper-unity54-scene-texture-preserve-v1'
SCENE_SOURCE = re.compile(r'(?:level[0-9]+|sharedassets[0-9]+\.assets|globalgamemanagers(?:\.assets)?)')


class GrasshopperScenePackage(GrasshopperPackage):
    codec_id = 'vn_unity_container:grasshopper-5x-scene-native'
    unity_versions = ('5.4.1p4',)
    variant = SCENE_VARIANT

    @classmethod
    def validate_config(cls, config):
        if (not isinstance(config, Mapping)
                or set(config) != {'variant', 'unity_version', 'asset_file', 'resource_files', 'text_members'}
                or config['variant'] != cls.variant or config['unity_version'] not in cls.unity_versions):
            fail('config', 'Select the qualified Grasshopper scene package and engine revision')
        asset, sidecars, text_members = config['asset_file'], config['resource_files'], config['text_members']
        if (type(asset) is not str or not SCENE_SOURCE.fullmatch(PurePosixPath(asset).name)
                or type(sidecars) not in (tuple, list) or tuple(sidecars) != (asset + '.resS',)
                or type(text_members) not in (tuple, list) or text_members):
            fail('config', 'Grasshopper scene textures require the exact matching resS sidecar')
        NativeFile(asset)
        NativeFile(sidecars[0])

    @staticmethod
    def describe_texture(prefix, unity_version, size):
        return describe(prefix, unity_version, size, streamed_sidecars=True)


class GrasshopperWardScenePackage(GrasshopperScenePackage):
    codec_id = 'vn_unity_container:grasshopper-ward-scene-native'
    unity_versions = ('5.6.4p4',)
    variant = 'grasshopper-unity56-ward-scene-texture-preserve-v1'


class GrasshopperWardShadowScenePackage(GrasshopperWardScenePackage):
    codec_id = 'vn_unity_container:grasshopper-ward-shadow-scene-native'
    variant = 'grasshopper-unity56-ward-shadow-scene-preserve-v1'

    @staticmethod
    def describe_texture(prefix, unity_version, size):
        return describe(prefix, unity_version, size, streamed_sidecars=True, ward_shadowmasks=True)

    @staticmethod
    def member_name(name, layout):
        if layout.native_format == 2:
            return name.removesuffix('.texture2d') + '.argb4444.texture2d'
        return GrasshopperWardScenePackage.member_name(name, layout)
