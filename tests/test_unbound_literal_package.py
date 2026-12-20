"""Owned native pair, normal SDK and mixed text/image projection regression."""
from io import BytesIO
from dataclasses import replace
import pytest

from tests.test_rewrite_unity_serialized import fixture, texture
from tests.test_unbound_i2_literals import owned
from plugins.vn_unity_container.unbound_literal_package import UnboundLiteralPackage, ID, VARIANT
from plugins.vn_unity_container.unbound_i2_literals import UnboundI2Literals, ID as TEXT_ID, VARIANT as TEXT
from plugins.vn_unity_container.unbound_plus_i2_package import ASSET, RESOURCE, LOCA_KEY
from plugins.vn_unity_container.texture import RawTextureCodec, VARIANT as IMAGE
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import (CodecRef, GameAssetRule, GamePackage, GameProfile, NativeFile,
                            NativePackageContext, GameAssetError, decode_png_rgba, encode_rgba_png)

CONTEXT = NativePackageContext('en', 'pl')
CONFIG = {'variant': VARIANT}


def sources():
    pixels = bytes(range(16))
    image = texture(streamed=True, resource=RESOURCE, unity_version='2020.3.31f1', pixels=pixels)
    data, _, _ = fixture([(1681,114,owned('  Hello {b}world{/b}<br> {$OwnedVariable}\nNext  ')),
                           (1682,28,image), (1683,1,b'owned opaque')],
                          version=22, unity_version='2020.3.31f1')
    return {ASSET:BytesIO(data), RESOURCE:BytesIO(b'GAP'+pixels+b'owned tail')}


def test_normal_sdk_mixed_literal_and_image_edits_fresh_import(tmp_path):
    registry, formats = GameAssetRegistry(), FormatRegistry()
    registry.register_package_codec(UnboundLiteralPackage())
    registry.register_image_codec(RawTextureCodec())
    formats.register(UnboundI2Literals())
    package = GamePackage(ASSET, CodecRef(ID,'1.0.0',CONFIG), (NativeFile(ASSET),NativeFile(RESOURCE)), (
        GameAssetRule('dialogue/*.loca','dialogue',CodecRef(TEXT_ID,'1.0.0',{'variant':TEXT})),
        GameAssetRule('class-28/*.texture2d','image',CodecRef(RawTextureCodec.codec_id,'1.0.0',
                     {'variant':IMAGE,'unity_version':'2020.3.31f1'}))))
    profile = GameProfile('owned:unbound-literals','1.0.0','Owned','Unity','Owned',(package,),source_locales=('en',))
    original = sources()
    work = create_workspace(original,profile,tmp_path/'work',registry,formats,context=CONTEXT,reserve_bytes=0)
    noop = export_workspace(work.root,tmp_path/'noop',registry,formats,reserve_bytes=0)
    for name,stream in original.items():
        assert (noop.root/name).read_bytes() == stream.getvalue()
    document = next(a for a in work.manifest['assets'] if a['kind']=='dialogue')
    image = next(a for a in work.manifest['assets'] if a['kind']=='image')
    text = UnboundI2Literals()
    parsed = text.parse((work.root/document['document_path']).read_bytes(),{'variant':TEXT})
    targets = {u.key:u.source+' changed' for u in parsed.units}
    changed = text.render(parsed,targets,{'variant':TEXT})
    frame = image['frames'][0]
    w,h,pixels = decode_png_rgba((work.root/frame['image_path']).read_bytes())
    pixels = bytes([pixels[0]^1])+pixels[1:]
    exported = export_workspace(work.root,tmp_path/'edited',registry,formats,
        document_replacements={document['document_path']:changed},
        image_replacements={frame['image_path']:encode_rgba_png(w,h,pixels)},reserve_bytes=0)
    with (exported.root/ASSET).open('rb') as a, (exported.root/RESOURCE).open('rb') as r:
        fresh = create_workspace({ASSET:a,RESOURCE:r},profile,tmp_path/'fresh',registry,formats,
                                 context=CONTEXT,reserve_bytes=0)
    doc2 = next(a for a in fresh.manifest['assets'] if a['kind']=='dialogue')
    parsed2 = text.parse((fresh.root/doc2['document_path']).read_bytes(),{'variant':TEXT})
    assert {u.key:u.source for u in parsed2.units} == targets
    image2 = next(a for a in fresh.manifest['assets'] if a['kind']=='image')
    assert decode_png_rgba((fresh.root/image2['frames'][0]['image_path']).read_bytes())[2] == pixels


@pytest.mark.parametrize('kind', ['foreign-language','markup','source-metadata'])
def test_native_package_rejects_noncanonical_protected_changes(kind):
    codec = UnboundLiteralPackage()
    inputs = sources()
    index = codec.inspect(inputs,CONFIG,context=CONTEXT)
    output = BytesIO()
    codec.read_member(inputs,index,LOCA_KEY,output,CONFIG,context=CONTEXT)
    body = output.getvalue()
    bad = body.replace(b'Witaj',b'Other') if kind=='foreign-language' else (
          body.replace(b'{b}',b'{w}') if kind=='markup' else bytes([body[0]^1])+body[1:])
    assert bad != body
    with pytest.raises(GameAssetError):
        codec.rebuild(inputs,index,{LOCA_KEY:BytesIO(bad)},
                      {ASSET:BytesIO(),RESOURCE:BytesIO()},CONFIG,context=CONTEXT)


def test_larger_native_sidecar_is_scoped_to_new_variant_and_preserves_opaque_tail():
    from plugins.vn_unity_container.unbound_plus_i2_package import (
        UnboundI2Plus, VARIANT as LEGACY, capture)
    inputs = sources()
    original = inputs[RESOURCE].getvalue()
    retained = original + b'\x5a'*(65*1024**2-len(original))
    inputs[RESOURCE] = BytesIO(retained)
    with pytest.raises(GameAssetError) as failure:
        capture(inputs)
    assert failure.value.code == 'limit'
    with pytest.raises(GameAssetError):
        UnboundI2Plus().inspect(inputs,{'variant':LEGACY},context=CONTEXT)
    codec = UnboundLiteralPackage()
    index = codec.inspect(inputs,CONFIG,context=CONTEXT)
    outputs = {ASSET:BytesIO(),RESOURCE:BytesIO()}
    codec.rebuild(inputs,index,{},outputs,CONFIG,context=CONTEXT)
    assert outputs[ASSET].getvalue() == inputs[ASSET].getvalue()
    assert outputs[RESOURCE].getvalue() == retained
    fresh = codec.inspect(outputs,CONFIG,context=CONTEXT)
    assert [(m.key,m.name)for m in fresh.members] == [(m.key,m.name)for m in index.members]
