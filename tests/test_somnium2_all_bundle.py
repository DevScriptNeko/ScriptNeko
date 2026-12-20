# SPDX-License-Identifier: GPL-3.0-only
from contextlib import ExitStack
from io import BytesIO
from struct import pack
from unittest import TestCase
from unittest.mock import patch
from plugins.vn_unity_container.somnium2_complete import Somnium2AllBundle,Somnium2AllRaw
from plugins.vn_unity_container.somnium2_assets import Somnium2TextureBundle
from plugins.vn_unity_container.bundle_textures import RangeReader,NodeStream
from plugins.vn_unity_container.texture import RawTextureCodec,VARIANT as RAW
from scriptneko.sdk import GameAssetError,decode_png_rgba,encode_rgba_png
from test_rewrite_unity_serialized import fixture,texture
from test_rewrite_unityfs import fixture as bundle

class SomniumAllBundleTests(TestCase):
 def test_rebuild_witnesses_use_captured_nodes_and_preserve_opaque_resource(self):
  unity='2020.3.30f1';root='CAB-capture';resource=root+'.resS';pixels=bytes(range(16));opaque=bytes(range(256))*12288
  body=texture(unity_version=unity,width=2,height=2,streamed=True,offset=0,resource=resource)
  asset,_,_=fixture([(2,28,body)],version=22,unity_version=unity)
  raw=bundle([(root,asset),(resource,pixels+opaque)],format_version=7,engine=unity,chunk_size=128*1024,metadata_method=3,block_method=3,node_flags={0:4,1:0})
  codec=Somnium2AllBundle();config=dict(variant=codec.variant);source=BytesIO(raw);index=codec.inspect(source,config)
  member=index.members[0];projection=BytesIO();codec.read_member(source,index,member.key,projection,config)
  image=Somnium2AllRaw();cfg=dict(variant=image.variant,unity_version=unity);doc=image.decode(projection.getvalue(),cfg);frame=doc.frames[0];w,h,rgba=decode_png_rgba(frame.png)
  target=bytes((9,71,133,211))+rgba[4:];changed=image.encode(doc,{frame.frame_id:encode_rgba_png(w,h,target)},cfg)
  witness=codec.writer.witness;calls=[]
  def captured(stream):
   self.assertNotIsInstance(stream,NodeStream)
   calls.append(stream)
   return witness(stream)
  out=BytesIO()
  with patch.object(codec.writer,'witness',side_effect=captured):codec.rebuild(source,index,{member.key:BytesIO(changed)},out,config)
  self.assertGreater(len(calls),0)
  fresh_source=BytesIO(out.getvalue());fresh=codec.inspect(fresh_source,config);reader=RangeReader(fresh_source,codec.bundle,fresh.state.bundle_index)
  node=next(n for n in fresh.state.bundle_index.state.nodes if n.name.decode()==resource)
  # Replacements append native pixels; existing resource bytes remain exact.
  actual=bytearray()
  for offset in range(0,node.size,65536):actual.extend(reader.read(node.offset+offset,min(65536,node.size-offset)))
  self.assertEqual(actual[:16+len(opaque)],pixels+opaque)
  projected=BytesIO();codec.read_member(fresh_source,fresh,fresh.members[0].key,projected,config)
  self.assertEqual(decode_png_rgba(image.decode(projected.getvalue(),cfg).frames[0].png)[2],target)
  self.assertEqual(source.getvalue(),raw)
 def test_exact_cross_cab_root_alias_and_mixed_cab_rebuild(self):
  unity='2020.3.30f1';root='CAB-owned';shared=root+'.sharedAssets';resource=shared+'.resS';pixels=bytes(range(16))
  main,_,_=fixture([(1,1,b'owned opaque node')],version=22,unity_version=unity)
  body=texture(unity_version=unity,width=2,height=2,streamed=True,offset=0,resource='archive:/'+root+'/'+resource)
  secondary,_,_=fixture([(2,28,body)],version=22,unity_version=unity)
  raw=bundle([(root,main),(shared,secondary),(resource,pixels)],format_version=7,engine=unity,metadata_method=3,block_method=3,node_flags={0:4,1:4,2:0})
  codec=Somnium2AllBundle();config=dict(variant=codec.variant);source=BytesIO(raw);index=codec.inspect(source,config);self.assertEqual(len(index.members),1)
  with self.assertRaises(GameAssetError):Somnium2TextureBundle().inspect(BytesIO(raw),dict(variant=Somnium2TextureBundle.variant))
  out=BytesIO();codec.read_member(source,index,index.members[0].key,out,config);image=Somnium2AllRaw();cfg=dict(variant=image.variant,unity_version=unity);doc=image.decode(out.getvalue(),cfg)
  frame=doc.frames[0];w,h,rgba=decode_png_rgba(frame.png);target=bytes((255,100,50,77))+rgba[4:];changed=image.encode(doc,{frame.frame_id:encode_rgba_png(w,h,target)},cfg)
  native=BytesIO();codec.rebuild(source,index,{index.members[0].key:BytesIO(changed)},native,config);fresh=codec.inspect(BytesIO(native.getvalue()),config);body=BytesIO();codec.read_member(BytesIO(native.getvalue()),fresh,fresh.members[0].key,body,config)
  self.assertEqual(decode_png_rgba(image.decode(body.getvalue(),cfg).frames[0].png)[2],target)
  original_reader=RangeReader(BytesIO(raw),codec.bundle,index.state.bundle_index);fresh_reader=RangeReader(BytesIO(native.getvalue()),codec.bundle,fresh.state.bundle_index)
  for before,after in zip(index.state.bundle_index.state.nodes,fresh.state.bundle_index.state.nodes,strict=True):
   if before.name.decode()==root:self.assertEqual(original_reader.read(before.offset,before.size),fresh_reader.read(after.offset,after.size))
 def test_streaming_mip_flag_is_preserved_only_by_new_exact_variant(self):
  unity='2020.3.30f1';raw=bytearray(texture(unity_version=unity));name_length=int.from_bytes(raw[:4],'little');position=(4+name_length+3)&~3;position=(position+6+3)&~3;position+=24+3;raw[position]=1;raw=bytes(raw)
  with self.assertRaises(GameAssetError):RawTextureCodec().decode(raw,dict(variant=RAW,unity_version=unity))
  codec=Somnium2AllRaw();cfg=dict(variant=codec.variant,unity_version=unity);doc=codec.decode(raw,cfg);self.assertEqual(codec.encode(doc,{},cfg),raw)
  frame=doc.frames[0];w,h,pixels=decode_png_rgba(frame.png);target=bytes((88,99,100,255))+pixels[4:];edited=codec.encode(doc,{frame.frame_id:encode_rgba_png(w,h,target)},cfg)
  self.assertEqual(edited[position],1);self.assertEqual(decode_png_rgba(codec.decode(edited,cfg).frames[0].png)[2],target)
