# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from io import BytesIO
from random import Random
from struct import pack, pack_into
import pytest
from plugins.vn_unity_container.letter_texture import (
    UNITY, LetterRgbaImage, LetterTextureLayout, LetterPhysicalTextures,
    LetterTextureBundle, field_positions)
from plugins.vn_unity_container.texture_package import VARIANT as PACKAGE
from plugins.vn_unity_container.exact_textures import level_size
from scriptneko.sdk import GameAssetError, NativePackageContext, decode_png_rgba, encode_rgba_png
from tests.test_rewrite_unity_serialized import texture, fixture as serialized, text
from tests.test_rewrite_unityfs import fixture as bundle

IMAGE = {'variant': LetterRgbaImage.variant, 'unity_version': UNITY}
CONTEXT = NativePackageContext('en', 'pl')


def fixture(fmt, tail=b''):
    blocks = {10: pack('<HHI', 0xf800, 0x07e0, 0),
              12: bytes([255, 0]) + bytes(6) + pack('<HHI', 0xf800, 0x07e0, 0)}
    if fmt not in blocks:
        pixels=Random(fmt).randbytes(16*16*(3 if fmt==3 else 4))
        return texture(native_format=fmt, width=16, height=16, pixels=pixels, unity_version=UNITY) + tail
    pixels = b''.join(blocks[fmt] * (level_size(max(1,16>>m),max(1,16>>m),fmt)//len(blocks[fmt])) for m in range(3))
    raw = texture(native_format=fmt, width=16, height=16, pixels=pixels[:level_size(16,16,fmt)], unity_version=UNITY)
    layout = LetterTextureLayout.describe_texture(raw, UNITY, len(raw))
    positions = field_positions(raw[:layout.pixel_offset], layout)
    prefix = bytearray(raw[:layout.pixel_offset])
    pack_into('<i', prefix, positions.complete, len(pixels))
    pack_into('<i', prefix, positions.native_format+4, 3)
    pack_into('<i', prefix, positions.inline_count, len(pixels))
    return bytes(prefix) + pixels + tail


@pytest.mark.parametrize('fmt', [3,4,10,12])
def test_owned_native_families_preserve_noop_mips_flags_and_exact_rgba(fmt):
    codec = LetterRgbaImage()
    raw = fixture(fmt, bytes(12))
    doc = codec.decode(raw, IMAGE)
    assert codec.encode(doc, {}, IMAGE) is raw
    assert codec.encode(doc, {f.frame_id:f.png for f in doc.frames}, IMAGE) is raw
    frame = doc.frames[0]
    pixels = Random(fmt).randbytes(frame.width*frame.height*4)
    if fmt==3: pixels = b''.join(pixels[i:i+3]+b'\xff' for i in range(0,len(pixels),4))
    changed = codec.encode(doc, {frame.frame_id:encode_rgba_png(frame.width,frame.height,pixels)}, IMAGE)
    fresh = codec.decode(changed, IMAGE)
    assert decode_png_rgba(fresh.frames[0].png)[2] == pixels
    assert [f.frame_id for f in fresh.frames] == [f.frame_id for f in doc.frames]
    for old,new in zip(doc.frames[1:],fresh.frames[1:],strict=True): assert decode_png_rgba(new.png)==decode_png_rgba(old.png)
    assert changed[-12:] == bytes(12)


def test_streamed_uint32_offsets_rebuild_without_changing_other_native_fields():
    inline = fixture(12)
    layout = LetterTextureLayout.describe_texture(inline, UNITY, len(inline))
    prefix = bytearray(inline[:layout.pixel_offset])
    pack_into('<i',prefix,len(prefix)-4,0)
    opaque = b'opaque-prefix'
    native = bytes(prefix) + pack('<II',len(opaque),layout.byte_count) + text('pixels.resS')
    asset,_,start = serialized([(1,28,native),(2,49,b'opaque object')],unity_version=UNITY)
    sources = {'owned.assets':BytesIO(asset),'pixels.resS':BytesIO(opaque+inline[layout.pixel_offset:]+b'opaque suffix')}
    cfg = {'variant':PACKAGE,'unity_version':UNITY,'asset_file':'owned.assets','resource_files':['pixels.resS']}
    writer,image = LetterPhysicalTextures(),LetterRgbaImage()
    index = writer.inspect(sources,cfg,context=CONTEXT)
    member, = index.members
    projected = BytesIO()
    writer.read_member(sources,index,member.key,projected,cfg,context=CONTEXT)
    doc = image.decode(projected.getvalue(),IMAGE)
    frame = doc.frames[0]
    pixels = Random(11).randbytes(frame.width*frame.height*4)
    changed = image.encode(doc,{frame.frame_id:encode_rgba_png(frame.width,frame.height,pixels)},IMAGE)
    outputs = {name:BytesIO() for name in sources}
    writer.rebuild(sources,index,{member.key:BytesIO(changed)},outputs,cfg,context=CONTEXT)
    assert outputs['pixels.resS'].getvalue().startswith(sources['pixels.resS'].getvalue())
    assert outputs['owned.assets'].getvalue()[start:start+len(asset)-start] == asset[start:]
    fresh = writer.inspect(outputs,cfg,context=CONTEXT)
    projected = BytesIO()
    writer.read_member(outputs,fresh,member.key,projected,cfg,context=CONTEXT)
    assert decode_png_rgba(image.decode(projected.getvalue(),IMAGE).frames[0].png)[2] == pixels
    assert fresh.members[0].state.layout.native_format == 4


def test_unreviewed_metadata_tail_versions_and_snapshot_rejected():
    codec = LetterRgbaImage()
    raw = fixture(10)
    doc = codec.decode(raw,IMAGE)
    for tail in (b'\x01',bytes(16)):
        with pytest.raises(GameAssetError): codec.decode(raw+tail,IMAGE)
    with pytest.raises(GameAssetError): codec.decode(raw,dict(IMAGE,unity_version='2020.3.30f1'))
    with pytest.raises(GameAssetError): codec.encode(replace(doc,state=None),{},IMAGE)
    with pytest.raises(GameAssetError): codec.encode(doc,{'missing':doc.frames[0].png},IMAGE)


def test_editor_top_left_maps_to_native_bottom_up_rows():
    red,green,blue,yellow=(bytes(v) for v in ((255,0,0,255),(0,255,0,255),(0,0,255,255),(255,255,0,255)))
    native=red+green+blue+yellow
    raw=texture(native_format=4,width=2,height=2,pixels=native,unity_version=UNITY)+bytes(12)
    codec=LetterRgbaImage();doc=codec.decode(raw,IMAGE);frame=doc.frames[0]
    assert decode_png_rgba(frame.png)==(2,2,blue+yellow+red+green)
    marker=bytes((9,8,7,6))
    changed=codec.encode(doc,{frame.frame_id:encode_rgba_png(2,2,marker+yellow+red+green)},IMAGE)
    layout=LetterTextureLayout.describe_texture(changed,UNITY,len(changed))
    assert changed[layout.pixel_offset:layout.pixel_offset+16]==red+green+marker+yellow


def test_unityfs6_native_bundle_retains_full_original_block_stream_and_new_pixels():
    asset,_,_ = serialized([(1,28,fixture(10,bytes(12)))],unity_version=UNITY)
    raw = bundle([('CAB-owned',asset)],format_version=6,engine=UNITY,metadata_method=3,block_method=3)
    source,codec = BytesIO(raw),LetterTextureBundle()
    cfg = {'variant':codec.variant}
    index = codec.inspect(source,cfg)
    output = BytesIO()
    codec.rebuild(source,index,{},output,cfg)
    assert output.getvalue()==raw
    member,=index.members
    projected=BytesIO();codec.read_member(source,index,member.key,projected,cfg)
    image=LetterRgbaImage();doc=image.decode(projected.getvalue(),IMAGE);frame=doc.frames[0]
    pixels=Random(3).randbytes(frame.width*frame.height*4)
    changed=image.encode(doc,{frame.frame_id:encode_rgba_png(frame.width,frame.height,pixels)},IMAGE)
    output=BytesIO();codec.rebuild(source,index,{member.key:BytesIO(changed)},output,cfg)
    fresh=codec.inspect(output,cfg);projected=BytesIO();codec.read_member(output,fresh,member.key,projected,cfg)
    assert decode_png_rgba(image.decode(projected.getvalue(),IMAGE).frames[0].png)[2]==pixels
    assert source.getvalue()==raw
