# SPDX-License-Identifier: GPL-3.0-only
"""Separate exact inline-empty-StreamingInfo routes for Somnium2 small bundles."""
from .somnium2_assets import Somnium2TextureBundle,Somnium2TextureWriter,Somnium2Bc1,Somnium2Bc3
from .somnium2_large import Somnium2LargeProjection,Somnium2LargeRaw

class Somnium2CompleteWriter(Somnium2TextureWriter):
 inline_tail=Somnium2LargeProjection.inline_tail

class Somnium2CompleteBundle(Somnium2TextureBundle):
 codec_id='vn_unity_container:somnium2-complete-texture-bundle'
 variant='somnium2-unity2020-complete-small-textures-v1'
 projection_type=Somnium2LargeProjection
 writer_type=Somnium2CompleteWriter

class Somnium2CompleteBc1(Somnium2Bc1):
 codec_id='vn_unity_container:somnium2-complete-bc1'
 variant='somnium2-unity2020-complete-bc1-empty-stream-v1'
 validate_tail=staticmethod(Somnium2LargeRaw.validate_tail)

class Somnium2CompleteBc3(Somnium2Bc3):
 codec_id='vn_unity_container:somnium2-complete-bc3'
 variant='somnium2-unity2020-complete-bc3-empty-stream-v1'
 validate_tail=staticmethod(Somnium2LargeRaw.validate_tail)

class Somnium2CompletePhysical(Somnium2CompleteWriter):
 codec_id="vn_unity_container:somnium2-complete-physical-textures"

# Distinct variants admit unchanged streaming-mip flags and explicit same-bundle
# CAB-root aliases. Existing providers keep their original strict defaults.
from .texture import describe
from .exact_textures import MAX_PIXELS
from .somnium2_large import Somnium2LargeArchive,Somnium2LargeBc7
from .somnium2_assets import UNITY
from scriptneko.sdk import GameAssetError

class Somnium2CompleteLayout:
 @staticmethod
 def describe_texture(prefix,unity_version,size):
  if unity_version!=UNITY:raise GameAssetError('variant','Select the qualified Somnium2 player')
  layout=describe(prefix,unity_version,size,allow_blocks=True,allow_bc7=True,allow_streaming_mipmaps=True)
  if layout.native_format in(10,12,25) and sum(max(1,layout.width>>m)*max(1,layout.height>>m) for m in range(layout.mip_count))>MAX_PIXELS:raise GameAssetError('limit','Somnium2 native mip views exceed their pixel budget')
  return layout

class Somnium2AllProjection(Somnium2CompleteLayout,Somnium2LargeProjection):pass
class Somnium2AllWriter(Somnium2CompleteLayout,Somnium2CompleteWriter):pass
class Somnium2AllBundle(Somnium2CompleteBundle):
 codec_id='vn_unity_container:somnium2-all-ldr-bundle'
 variant='somnium2-unity2020-all-ldr-native-textures-v1'
 projection_type=Somnium2AllProjection
 writer_type=Somnium2AllWriter
 single_group=False
 @staticmethod
 def source_aliases(member,resources,index):
  roots=[m.name for m in index.members if m.state.flags==4]
  return tuple(dict.fromkeys((alias,resource) for resource in resources for alias in [f'archive:/{resource}',*(f'archive:/{root}/{resource}' for root in roots)]))

class Somnium2AllLarge(Somnium2LargeArchive):
 codec_id='vn_unity_container:somnium2-all-ldr-large'
 variant='somnium2-unity2020-all-ldr-fixed-large-v1'
 projection_type=Somnium2AllProjection
class Somnium2AllPhysical(Somnium2AllWriter):
 codec_id='vn_unity_container:somnium2-all-ldr-physical'
class Somnium2AllRaw(Somnium2CompleteLayout,Somnium2LargeRaw):
 codec_id='vn_unity_container:somnium2-all-ldr-raw'
 variant='somnium2-unity2020-all-ldr-raw-v1'
class Somnium2AllBc1(Somnium2CompleteLayout,Somnium2CompleteBc1):
 codec_id='vn_unity_container:somnium2-all-ldr-bc1'
 variant='somnium2-unity2020-all-ldr-bc1-v1'
class Somnium2AllBc3(Somnium2CompleteLayout,Somnium2CompleteBc3):
 codec_id='vn_unity_container:somnium2-all-ldr-bc3'
 variant='somnium2-unity2020-all-ldr-bc3-v1'
class Somnium2AllBc7(Somnium2CompleteLayout,Somnium2LargeBc7):
 codec_id='vn_unity_container:somnium2-all-ldr-bc7'
 variant='somnium2-unity2020-all-ldr-bc7-v1'


# SPDX-License-Identifier: GPL-3.0-only
"""Steam nirvanA 2020.3.30f1 AI Sight. The CAB stays byte-exact. Only fixed LDR mip ranges are writable."""
from collections import Counter

from scriptneko.sdk import GameAssetError

from .circus_storage import BLOCK, CONFIG
from .somnium2_assets import UNITY
from .somnium2_large import Somnium2LargeBundle

_CAB_SIZE = 190728
_DATA_SIZE = 259324312
_CAB_DIGEST = "9229648f196520e375bedd05213877e960e1ed9c04b817a770eeb7327df642e8"
_CAB = b"CAB-effa5ce2f884fa94074c6492d93ea063"


class SightStorage(Somnium2LargeBundle):
    def inspect(self, source, config=CONFIG):
        index = self._inspect(source, config, private_node_limit=256 * 1024**2)
        s = index.state
        player, end = self._string(source, 12)
        engine, _ = self._string(source, end)
        if (s.format != 7 or s.flags != 0x43 or any(s.metadata[:16]) or any(s.header_padding)
                or s.data_padding or len(s.nodes) != 2 or player != b"5.x.x" or engine != UNITY.encode()
                or not s.blocks or any(b.flags not in (0, 3) or not 0 < b.expanded <= BLOCK for b in s.blocks)):
            raise GameAssetError("variant", "Expected the Steam AI Sight UnityFS7 layout")
        cab, resource = s.nodes
        if ((cab.name, cab.flags, cab.offset, cab.size) != (_CAB, 4, 0, _CAB_SIZE)
                or (resource.name, resource.flags, resource.offset, resource.size)
                != (_CAB + b".resS", 0, _CAB_SIZE, _DATA_SIZE) or s.expanded != _CAB_SIZE + _DATA_SIZE):
            raise GameAssetError("geometry", "AI Sight must keep the original two node boundaries")
        return index


class Somnium2Sight(Somnium2AllLarge):
    codec_id = "vn_unity_container:somnium2-aisight-fixed"
    variant = "somnium2-unity2020-aisight-fixed-v1"
    outer_type = SightStorage

    def inspect(self, source, config):
        index = super().inspect(source, config)
        inner = index.state.inner.state
        cab, resource = inner.files
        if (cab[0] != _CAB.decode() or cab[1] != _CAB_SIZE or cab[2].hex() != _CAB_DIGEST
                or resource[:2] != (_CAB.decode() + ".resS", _DATA_SIZE)):
            raise GameAssetError("metadata", "AI Sight requires the exact serialized CAB")
        if (Counter(o.state.class_id for o in inner.asset_index.members) != {28: 199, 213: 199, 142: 1}
                or Counter(m.state.layout.native_format for m in index.members) != {10: 195, 4: 4}):
            raise GameAssetError("variant", "Unexpected AI Sight object inventory")
        cursor = 0
        for member in sorted(index.members, key=lambda x: x.state.pixel_offset):
            e = member.state
            if (e.pixel_file != resource[0] or not e.layout.stream_path or e.pixel_offset != cursor
                    or e.layout.byte_count <= 0):
                raise GameAssetError("geometry", "Expected disjoint contiguous AI Sight texture ranges")
            cursor += e.layout.byte_count
        if cursor != _DATA_SIZE:
            raise GameAssetError("geometry", "The AI Sight source must be completely covered")
        return index
