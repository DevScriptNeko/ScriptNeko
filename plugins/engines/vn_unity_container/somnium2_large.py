# SPDX-License-Identifier: GPL-3.0-only
"""Private fixed-span Unity2020 UI/extra texture sources, no global cap changes."""
import re
from scriptneko.sdk import GameAssetError
from .circus_storage import CircusBundle,CONFIG,BLOCK
from .mermaid_large import MermaidLargeBundle,MermaidLargeLeaf,MermaidLargeProjection,MermaidLargeRaw
from .somnium2_assets import Somnium2TextureProjection,Somnium2Bc7,UNITY

LIMIT=640*1024**2

def fail(message):raise GameAssetError('variant',message)

class Somnium2LargeBundle(CircusBundle):
 storage_read_limit=BLOCK
 block=MermaidLargeBundle.block
 rebuild_blocks=MermaidLargeBundle.rebuild_blocks
 def inspect(self,source,config=CONFIG):
  index=self._inspect(source,config,private_node_limit=LIMIT);s=index.state
  player,pos=self._string(source,12);engine,_=self._string(source,pos)
  if s.format!=7 or s.flags!=0x43 or any(s.metadata[:16]) or any(s.header_padding) or s.data_padding or len(s.nodes)!=2 or player!=b'5.x.x' or engine!=UNITY.encode():fail('Select the exact Somnium2 UnityFS7 CAB/resS layout')
  cab,resource=s.nodes
  if cab.offset!=0 or cab.flags!=4 or not re.fullmatch(rb'CAB-[0-9a-f]{32}',cab.name) or resource.name!=cab.name+b'.resS' or resource.flags!=0 or cab.size!=resource.offset or resource.offset+resource.size!=s.expanded or s.expanded>LIMIT or max(cab.size,resource.size)<=256*1024**2:fail('Somnium2 large source must keep its native paired extents')
  if not s.blocks or any(b.flags not in(0,3) or not 0<b.expanded<=BLOCK for b in s.blocks):fail('Somnium2 large textures need bounded independent raw/LZ4HC blocks')
  return index
 @staticmethod
 def rebuilt_nodes(state,total):
  if total!=state.expanded:fail('Somnium2 large source must keep its exact native extent')
  return state.nodes

class Somnium2LargeProjection(Somnium2TextureProjection):
 inline_tail=MermaidLargeProjection.inline_tail

class Somnium2LargeArchive(MermaidLargeLeaf):
 codec_id='vn_unity_container:somnium2-large-textures'
 variant='somnium2-unity2020-large-fixed-pixels-v1'
 outer_type=Somnium2LargeBundle
 projection_type=Somnium2LargeProjection
 unity_version=UNITY

class Somnium2LargeRaw(MermaidLargeRaw):
 codec_id='vn_unity_container:somnium2-large-raw'
 variant='somnium2-unity2020-large-raw-empty-stream-v1'
 unity_version=UNITY

class Somnium2LargeBc7(Somnium2Bc7):
 codec_id='vn_unity_container:somnium2-large-bc7'
 variant='somnium2-unity2020-large-bc7-empty-stream-v1'
 validate_tail=staticmethod(Somnium2LargeRaw.validate_tail)
