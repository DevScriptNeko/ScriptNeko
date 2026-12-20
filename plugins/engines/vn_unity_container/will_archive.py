"""Plain native WILL UnityFS assets with bounded, immutable prefix offsets.

SPDX-License-Identifier: GPL-3.0-only
"""
from .offset_archive import OffsetArchive
from .corpse_factory_texture import CorpseFactoryBc7
from .seabed_texture_archive import SeaBedTextureArchive
from .coffee2_stream_package import SelectedTextTexturePackage, TextRecord
from .texture_package import SerializedTexturePackageCodec
from .simple_textasset import decode, MAX_SCRIPT
from .naninovel_texture import NaninovelTextureLayout, NaninovelBlockTexture
from .serialized import VARIANT as SERIALIZED
from .freeze import configuration

UNITY = '2017.4.5f1'
VARIANT = 'will-unity2017-plain-offset-objects-v1'


class WillLayout(NaninovelTextureLayout):
    unity_version = UNITY
    allow_bc7 = True


class WillPhysical(WillLayout, SelectedTextTexturePackage):
    unity_versions = (UNITY,)
    offset_format = 'I'
    max_text = 4 * MAX_SCRIPT

    @classmethod
    def validate_config(cls, config):
        base = dict(config)
        base.pop('text_members', None)
        SerializedTexturePackageCodec.validate_config(base)

    def inspect(self, sources, config, *, context):
        params = dict(configuration(config))
        native = self.serialized.inspect(sources[params['asset_file']],
                                         {'variant': SERIALIZED, 'unity_version': UNITY})
        names = []
        for member in native.members:
            if member.state.class_id != 49 or member.size > self.max_text + 4104:
                continue
            position = native.state.data_offset + member.state.relative_offset
            prefix = self.serialized.read(sources[params['asset_file']], position, min(member.size, 64))
            # Only the one known localization TextAsset is editable. Story
            # metadata, routing tables and other TextAssets remain opaque.
            if prefix[:14] == b'\x0a\0\0\0strings.po':
                text = decode(self.serialized.read(sources[params['asset_file']], position, member.size),
                              max_script=self.max_text)
                if text.text.startswith('msgid ') or text.text.startswith('#'):
                    names.append(member.name)
        params['text_members'] = names
        return super().inspect(sources, params, context=context)


class WillLeafArchive(SeaBedTextureArchive):
    codec_id = 'vn_unity_container:will-inner-objects'
    variant = 'will-unity2017-inner-objects-v1'
    writer_type = WillPhysical
    projection_type = WillPhysical

    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        # Extend this operation's private closed schema by exactly the known
        # immutable native TextAsset descriptor, retaining fresh source hashes
        # and complete opaque serialized metadata in every proof comparison.
        self._proof_schema = dict(self._proof_schema)
        self._proof_schema[TextRecord] = (14, ('asset_file', 'offset', 'prefix', 'bom', 'envelope'))


class WillArchive(OffsetArchive):
    codec_id = 'vn_unity_container:will-offset-objects'
    variant = VARIANT

    def __init__(self, cancellation=None):
        super().__init__(WillLeafArchive(cancellation), {'variant': WillLeafArchive.variant}, cancellation)


class WillBc1(WillLayout, NaninovelBlockTexture):
    codec_id, family = 'vn_unity_container:will-bc1', 'bc1'
    variant = 'will-unity2017-bc1-palette-v1'


class WillBc3(WillLayout, NaninovelBlockTexture):
    codec_id, family = 'vn_unity_container:will-bc3', 'bc3'
    variant = 'will-unity2017-bc3-palette-v1'


class WillBc7(WillLayout, CorpseFactoryBc7):
    codec_id = "vn_unity_container:will-bc7"
    variant = "will-unity2017-bc7-exact-v1"
