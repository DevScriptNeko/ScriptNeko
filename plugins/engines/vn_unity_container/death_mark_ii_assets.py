"""Exact Death Mark II native text and texture routing.

SPDX-License-Identifier: GPL-3.0-only
"""
from .buried_speech_package import LinkedSpeechPair
from .coffee2_stream_package import Coffee2StreamPackage
from .corpse_factory_texture import (
    CorpseFactoryBc1, CorpseFactoryBc3, CorpseFactoryBc7, CorpseFactoryTextureLayout,
)
from .death_mark_ii import MAGIC, SCENARIO_LIMIT, TEXT_LIMIT, validate_replacement
from .letter_xml_archive import CabSidecarArchive
from .seabed_texture_archive import SeaBedTextureArchive
from .texture_package import SerializedTexturePackageCodec

UNITY = '2022.3.1f1'
PREFIX = 'SpiritHunter3_Data/StreamingAssets/aa/StandaloneWindows64/'
VARIANT = 'death-mark-ii-unity2022-linked-text-v1'
TABLE = PREFIX + 'database_assets_all.bundle'
SCENARIO = PREFIX + 'systemmodule_assets_all.bundle'


class DeathMarkTextArchive(CabSidecarArchive):
    variant = VARIANT
    unity_version = UNITY

    @staticmethod
    def accepts(member):
        return (member.state.class_id, member.state.path_id) in {
            (114, -744526044527639227),
            (49, 6782843932260529245),
        }


class DeathMarkSpeechPackage(LinkedSpeechPair):
    codec_id = 'vn_unity_container:death-mark-ii-linked-text'
    archive_class = DeathMarkTextArchive
    variant, magic = VARIANT, MAGIC
    story, scenario = TABLE, SCENARIO
    member_name = 'english.textdata'
    story_limit, scenario_limit = TEXT_LIMIT, SCENARIO_LIMIT
    validate_replacement = staticmethod(validate_replacement)


class DeathMarkTextureLayout(CorpseFactoryTextureLayout):
    unity_version = UNITY


class DeathMarkBc1(DeathMarkTextureLayout, CorpseFactoryBc1):
    codec_id = 'vn_unity_container:death-mark-ii-bc1'
    variant = 'death-mark-ii-bc1-palette-v1'


class DeathMarkBc3(DeathMarkTextureLayout, CorpseFactoryBc3):
    codec_id = 'vn_unity_container:death-mark-ii-bc3'
    variant = 'death-mark-ii-bc3-palette-v1'


class DeathMarkBc7(DeathMarkTextureLayout, CorpseFactoryBc7):
    codec_id = 'vn_unity_container:death-mark-ii-bc7'
    variant = 'death-mark-ii-bc7-exact-v1'


class DeathMarkTextureProjection(DeathMarkTextureLayout, SerializedTexturePackageCodec):
    pass


class DeathMarkTextureWriter(DeathMarkTextureLayout, Coffee2StreamPackage):
    unity_versions = (UNITY,)


class DeathMarkTextureArchive(SeaBedTextureArchive):
    codec_id = 'vn_unity_container:death-mark-ii-texture-archive'
    variant = 'death-mark-ii-unity2022-raw-bc-stream64-v1'
    projection_type = DeathMarkTextureProjection
    writer_type = DeathMarkTextureWriter
