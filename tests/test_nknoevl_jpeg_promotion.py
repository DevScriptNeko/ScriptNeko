"""Owned NekoNovel opaque JPEG promotion, native pixels and snapshot refusal."""
from dataclasses import replace
from io import BytesIO
from PIL import Image
import pytest

from plugins.vn_nknoevl_extra.jpeg_png import NKLosslessJpeg, CONFIG
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png


def jpeg(*, progressive=False):
    out = BytesIO()
    with Image.new('RGB',(36,37),(41,99,137)) as image:
        image.save(out, format='JPEG', progressive=progressive, comment=b'Owned JPEG metadata')
    return out.getvalue()


@pytest.mark.parametrize('progressive',[False,True])
def test_native_opaque_arbitrary_pixels_promote_without_jpeg_loss(progressive):
    codec, raw = NKLosslessJpeg(), jpeg(progressive=progressive)
    doc = codec.decode(raw,CONFIG)
    assert codec.encode(doc,{},CONFIG) == raw
    width,height,pixels = decode_png_rgba(doc.frames[0].png)
    target = bytes((19,47,227,255))+pixels[4:]
    output = codec.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(width,height,target)},CONFIG)
    assert output.startswith(b'\x89PNG\r\n\x1a\n')
    assert decode_png_rgba(codec.decode(output,CONFIG).frames[0].png)[2] == target
    assert b'Owned JPEG metadata' in output
    assert codec.encode(codec.decode(output,CONFIG),{},CONFIG) == output


def test_alpha_forged_document_and_wrong_geometry_remain_rejected():
    codec = NKLosslessJpeg()
    doc = codec.decode(jpeg(),CONFIG)
    width,height,pixels = decode_png_rgba(doc.frames[0].png)
    with pytest.raises(GameAssetError):
        codec.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(width,height,bytes((19,47,227,0))+pixels[4:])},CONFIG)
    with pytest.raises(GameAssetError):
        codec.encode(replace(doc,frames=(replace(doc.frames[0],frame_id='forged'),)),{},CONFIG)
    with pytest.raises(GameAssetError):
        codec.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(1,1,bytes((19,47,227,255)))},CONFIG)
    with pytest.raises(GameAssetError):
        codec.decode(jpeg(),{'variant':'unqualified-loader'})


def test_original_post_eoi_bytes_remain_inert_and_exact_after_promotion():
    codec = NKLosslessJpeg()
    tail = b'Owned opaque suffix\0\x01\xff\xd9'
    raw = jpeg()+tail
    document = codec.decode(raw,CONFIG)
    assert codec.encode(document,{},CONFIG) == raw
    width,height,pixels = decode_png_rgba(document.frames[0].png)
    target = encode_rgba_png(width,height,bytes((19,47,227,255))+pixels[4:])
    output = codec.encode(document,{document.frames[0].frame_id:target},CONFIG)
    assert tail in output
    fresh = codec.decode(output,CONFIG)
    assert decode_png_rgba(fresh.frames[0].png) == decode_png_rgba(target)
    assert codec.encode(fresh,{},CONFIG) == output
