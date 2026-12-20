"""Corpse Factory exact script objects and graphics in one physical asset set.

SPDX-License-Identifier: GPL-3.0-only
"""
from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError

from .coffee2_stream_package import Coffee2StreamPackage, TextRecord, fail
from .corpse_factory import MAX_SIZE, header, opaque_shape, parse
from .corpse_factory_texture import UNITY, CorpseFactoryTextureLayout
from .freeze import configuration, mapping
from .texture_package import SerializedTexturePackageCodec

ASSET = 'CORPSE FACTORY_Data/resources.assets'
SIDECAR = ASSET + '.resS'
SCRIPT_IDS = frozenset(range(9127, 9150)) - {9129, 9130, 9140, 9143, 9148}
SCRIPTS = frozenset(f'class-114/path-p{key}.object' for key in SCRIPT_IDS)


class CorpseFactoryPackage(CorpseFactoryTextureLayout, Coffee2StreamPackage):
    codec_id = 'vn_unity_container:corpse-factory-native'
    unity_versions = (UNITY,)
    max_text = MAX_SIZE
    max_source = 2 * 1024**3
    max_group = 3 * 1024**3

    @staticmethod
    def validate_config(config):
        try:
            value = configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Invalid Corpse Factory package configuration') from error
        if (value.get('asset_file') != ASSET or value.get('resource_files') != (SIDECAR,)
                or value.get('unity_version') != UNITY):
            fail('config', 'Select the exact Corpse Factory physical asset set')
        SerializedTexturePackageCodec.validate_config(value)

    def inspect(self, sources, config, *, context):
        try:
            config = configuration(config)
            sources = mapping(sources, 2)
        except ValueError as error:
            raise GameAssetError('mapping', 'Invalid Corpse Factory asset source mapping') from error
        index = super().inspect(sources, config, context=context)
        asset_index = index.state.asset_index
        members = []
        for native in asset_index.members:
            if native.name not in SCRIPTS:
                continue
            if native.state.type_id != 21 or not 64 <= native.size <= MAX_SIZE:
                fail('variant', 'Selected Corpse Factory Script object differs from its native layout')
            offset = asset_index.state.data_offset + native.state.relative_offset
            try:
                header(self.serialized.read(sources[ASSET], offset, min(native.size, 512 * 1024)))
            except FormatError as error:
                raise GameAssetError('variant', 'Invalid native Corpse Factory Script header') from error
            members.append(ArchiveMember(native.key, native.name, native.size, TextRecord(ASSET, offset, b'', b'')))
        if len(members) != len(SCRIPTS):
            fail('sources', 'A selected Corpse Factory Script object is missing')
        return ArchiveIndex(self.codec_id, index.members + tuple(members), index.state)

    def validate_text_replacement(self, entry, original, raw):
        if raw == original:
            return
        try:
            baseline, fresh = parse(original), parse(raw)
        except FormatError as error:
            raise GameAssetError('metadata', 'Invalid edited Corpse Factory script') from error
        if ([(u.key, u.speaker) for u in baseline.units] != [(u.key, u.speaker) for u in fresh.units]
                or opaque_shape(fresh) != opaque_shape(baseline)):
            fail('metadata', 'Corpse Factory replacement changed opaque native data')
