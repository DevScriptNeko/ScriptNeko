"""Exact untransformed UnityFS offset wrappers for The Mermaid's Curse.

SPDX-License-Identifier: GPL-3.0-only
"""
from .letter_xml_archive import CabSidecarArchive
from .offset_archive import OffsetArchive

from .coffee2_stream_package import Coffee2StreamPackage
from .corpse_factory_texture import CorpseFactoryBc1, CorpseFactoryBc3, CorpseFactoryBc7, CorpseFactoryTextureLayout
from .seabed_texture_archive import SeaBedTextureArchive
from .texture_package import SerializedTexturePackageCodec


UNITY = '6000.0.46f1'


class MermaidTextLeaf(CabSidecarArchive):
    variant = 'mermaid-unity6-native-textassets-v1'
    unity_version = UNITY

    @staticmethod
    def accepts(member):
        return member.state.class_id == 49


class MermaidTextArchive(OffsetArchive):
    codec_id = 'vn_unity_container:mermaid-text-archive'
    variant = 'mermaid-unity6-offset-text-v1'
    padding_alignment = 4

    def __init__(self, cancellation=None):
        leaf = MermaidTextLeaf(cancellation)
        super().__init__(leaf, {'variant': leaf.variant}, cancellation)



class MermaidTextureLayout(CorpseFactoryTextureLayout):
    unity_version = UNITY


class MermaidBc1(MermaidTextureLayout, CorpseFactoryBc1):
    codec_id = 'vn_unity_container:mermaid-bc1'
    variant = 'mermaid-unity6-bc1-palette-v1'


class MermaidBc3(MermaidTextureLayout, CorpseFactoryBc3):
    codec_id = 'vn_unity_container:mermaid-bc3'
    variant = 'mermaid-unity6-bc3-palette-v1'


class MermaidBc7(MermaidTextureLayout, CorpseFactoryBc7):
    codec_id = 'vn_unity_container:mermaid-bc7'
    variant = 'mermaid-unity6-bc7-exact-v1'


class MermaidTextureProjection(MermaidTextureLayout, SerializedTexturePackageCodec):
    pass


class MermaidTextureWriter(MermaidTextureLayout, Coffee2StreamPackage):
    unity_versions = (UNITY,)


class MermaidTextureLeaf(SeaBedTextureArchive):
    variant = 'mermaid-unity6-native-textures-v1'
    projection_type = MermaidTextureProjection
    writer_type = MermaidTextureWriter


class MermaidTextureArchive(OffsetArchive):
    codec_id = 'vn_unity_container:mermaid-texture-archive'
    variant = 'mermaid-unity6-offset-textures-v1'
    padding_alignment = 4

    def __init__(self, cancellation=None):
        leaf = MermaidTextureLeaf(cancellation)
        super().__init__(leaf, {'variant': leaf.variant}, cancellation)
