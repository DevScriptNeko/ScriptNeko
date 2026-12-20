"""Synthetic HFNT pages; no original game/font assets are distributed."""
from dataclasses import replace
from struct import pack,pack_into
import pytest
from plugins.vn_hunex_pc.hfnt import HfntPal4,VARIANT,layout
from scriptneko.sdk import GameAssetError,encode_rgba_png,decode_png_rgba

CONFIG={'variant':VARIANT}


def fixture(flags=0xc0000000):
    header=b'HFNT\0\0\1\0'+pack('<4I',4,2|(2<<16),2|(2<<16),64)+bytes(40)
    table=b'HGTC\0\0\1\0'+pack('<I',2)+bytes(20)
    table+=pack('<8I',123,4|(2<<16),4|(2<<16),flags,96,160,0,0)
    table+=pack('<8I',456,4|(2<<16),4|(2<<16),flags,164,228,0,0)
    palette=b''.join(bytes((77+i,88+i,i*16,255-i*8))for i in range(16))
    return header+table+palette+bytes((0x10,0x32,0x54,0x76))+palette+bytes((0x98,0xba,0xdc,0xfe))+b'opaque-suffix'


@pytest.mark.parametrize('flags',[0x40000000,0xc0000000])
def test_native_low_nibble_first_luminance_alpha_and_noop(flags):
    raw=fixture(flags);codec=HfntPal4();document=codec.decode(raw,CONFIG)
    assert len(document.frames)==2
    pixels=decode_png_rgba(document.frames[0].png)[2]
    assert pixels==b''.join(bytes((i*16,)*3+(255-i*8,))for i in range(8))
    assert codec.encode(document,{},CONFIG)==raw
    assert codec.encode(document,{f.frame_id:f.png for f in document.frames},CONFIG)==raw


def test_mixed_page_edits_native_fresh_pixels_and_opaque_metadata():
    raw=fixture();codec=HfntPal4();document=codec.decode(raw,CONFIG)
    targets={};expected={}
    for frame in document.frames:
        rgba=b''.join(bytes((i*12+3,)*3+(250-i*7,))for i in range(8))
        targets[frame.frame_id]=encode_rgba_png(4,2,rgba);expected[frame.frame_id]=rgba
    result=codec.encode(document,targets,CONFIG)
    assert result[:160]==raw[:160]and result.endswith(b'opaque-suffix')
    # Palette B/G are opaque to the native A8L8 upload route.
    for auxiliary,offset,w,h in layout(raw):
        assert result[auxiliary:auxiliary+64:4]==raw[auxiliary:auxiliary+64:4]
        assert result[auxiliary+1:auxiliary+64:4]==raw[auxiliary+1:auxiliary+64:4]
    fresh=codec.decode(result,CONFIG)
    assert {f.frame_id:decode_png_rgba(f.png)[2]for f in fresh.frames}==expected


@pytest.mark.parametrize('bad',['opaque','flags','range','overlap','suffix','dimensions'])
def test_unknown_layout_and_forged_document_rejected(bad):
    raw=bytearray(fixture());codec=HfntPal4()
    if bad=='opaque':
        doc=codec.decode(bytes(raw),CONFIG)
        with pytest.raises(GameAssetError):codec.encode(replace(doc,raw=bytes(raw[:-1])+b'!'),{},CONFIG)
        return
    if bad=='flags':pack_into('<I',raw,108,0x04000000)
    elif bad=='range':pack_into('<I',raw,116,0x7fffffff)
    elif bad=='overlap':pack_into('<I',raw,116,96)
    elif bad=='suffix':raw[30]=1
    else:pack_into('<I',raw,100,3|(2<<16))
    with pytest.raises(GameAssetError):codec.decode(bytes(raw),CONFIG)


def test_nonrepresentable_rgb_unknown_page_and_config_rejected():
    codec=HfntPal4();document=codec.decode(fixture(),CONFIG)
    with pytest.raises(GameAssetError):codec.encode(document,{'font-page-00':encode_rgba_png(4,2,bytes((1,2,3,255))*8)},CONFIG)
    with pytest.raises(GameAssetError):codec.encode(document,{'absent':b'bad'},CONFIG)
    with pytest.raises(GameAssetError):codec.decode(fixture(),{'variant':'unknown'})


def test_more_than_sixteen_distinct_la_pairs_rejected():
    raw=bytearray(fixture());# owned wider page with enough pixels
    # Build an independent one-page 18x2 atlas.
    header=bytes(raw[:64]);table=b'HGTC\0\0\1\0'+pack('<I',1)+bytes(20)
    table+=pack('<8I',1,18|(2<<16),18|(2<<16),0xc0000000,64,128,0,0)
    native=header+table+bytes(64)+bytes(18)
    codec=HfntPal4();document=codec.decode(native,CONFIG)
    rgba=b''.join(bytes((i,i,i,255))for i in range(36))
    with pytest.raises(GameAssetError):codec.encode(document,{'font-page-00':encode_rgba_png(18,2,rgba)},CONFIG)
