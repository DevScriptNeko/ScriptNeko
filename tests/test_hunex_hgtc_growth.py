"""Native RGB/indexed promotion admits arbitrary RGBA without palette loss."""
from dataclasses import replace
from struct import pack,unpack_from
import pytest
from tests.test_hunex_pc_codecs import texture
from plugins.vn_hunex_pc.hgtc_growth import HgtcGrowingRgba,VARIANT,layout
from plugins.vn_hunex_pc.hgtc import HgtcBgra,VARIANT as LEGACY
from scriptneko.sdk import encode_rgba_png,decode_png_rgba,GameAssetError

CONFIG={'variant':VARIANT}


@pytest.mark.parametrize('mode',[4,5,8,0x20,0x21])
def test_all_source_modes_edit_and_fresh_exact_with_native_mode_and_opaque_bytes(mode):
    palette=bytes(range(256))*4 if mode>=0x20 else b''
    source=texture(mode<<24,bytes([0,1])if palette else bytes(range(6 if mode==8 else 8)),palette)+b'opaque tail'
    codec=HgtcGrowingRgba();doc=codec.decode(source,CONFIG)
    assert codec.encode(doc,{},CONFIG)==source
    target=bytes([113,17,191,73,231,19,29,91]);result=codec.encode(doc,{'texture-00':encode_rgba_png(2,1,target)},CONFIG)
    assert decode_png_rgba(codec.decode(result,CONFIG).frames[0].png)[2]==target
    if mode not in(4,5):
        assert result[:44]==source[:44]and result[56:len(source)]==source[56:]
        assert unpack_from('<I',result,44)[0]in(0x04000000,0x05000000)
        assert unpack_from('<I',result,48)[0]==0
    assert codec.encode(codec.decode(result,CONFIG),{},CONFIG)==result


def test_more_than_256_colors_is_lossless_and_legacy_stays_restricted():
    w,h=257,1;header=pack('<8I',0x43544748,0x10000,1,0,0,0,0,0)
    dim=w|(h<<16);source=header+pack('<8I',73,dim,dim,0x21000000,64,1088,12,34)+bytes(1024)+bytes(w)
    pixels=b''.join(bytes([i&255,i>>8,19,79])for i in range(w));target=encode_rgba_png(w,h,pixels)
    codec=HgtcGrowingRgba();output=codec.encode(codec.decode(source,CONFIG),{'texture-00':target},CONFIG)
    assert decode_png_rgba(codec.decode(output,CONFIG).frames[0].png)[2]==pixels
    assert output[:44]==source[:44]and output[56:len(source)]==source[56:]
    old=HgtcBgra()
    with pytest.raises(GameAssetError):old.encode(old.decode(source,{'variant':LEGACY}),{'texture-00':target},{'variant':LEGACY})


def test_forged_snapshot_unknown_mode_and_changed_geometry_reject():
    raw=texture(4<<24,bytes(8));codec=HgtcGrowingRgba();doc=codec.decode(raw,CONFIG)
    with pytest.raises(GameAssetError):codec.encode(replace(doc,frames=()),{},CONFIG)
    with pytest.raises(GameAssetError):codec.encode(doc,{'missing':doc.frames[0].png},CONFIG)
    with pytest.raises(GameAssetError):codec.encode(doc,{'texture-00':encode_rgba_png(1,1,bytes(4))},CONFIG)
    bad=raw[:44]+pack('<I',0x84000000)+raw[48:]
    with pytest.raises(GameAssetError):layout(bad,len(bad))
