"""Owned native bodies qualify simultaneous edits and immutable envelopes."""
from io import BytesIO
from dataclasses import replace
import pytest

from tests.test_rewrite_unity_serialized import fixture, texture
from tests.test_unbound_initial_ui import fixture as ui_body
from tests.test_unbound_i2_literals import owned
from plugins.vn_unity_container.unbound_ui_package import (
    UnboundUiLiteralPackage, UnboundUiGraphicsPackage, UnboundUiStandalonePackage,
    LITERAL_VARIANT, GRAPHICS_VARIANT, STANDALONE_VARIANT, PREFIX)
from plugins.vn_unity_container.unbound_plus_i2_composition import ASSET, RESOURCE
from plugins.vn_unity_container.unbound_plus_i2_package import LOCA_KEY
from plugins.vn_unity_container.unbound_initial_ui import UnboundInitialUi, VARIANT as UI
from plugins.vn_unity_container.unbound_i2_literals import UnboundI2Literals, VARIANT as TEXT
from plugins.vn_unity_container.texture import RawTextureCodec, VARIANT as IMAGE
from scriptneko.sdk import GameAssetError, NativePackageContext, encode_rgba_png, decode_png_rgba

CONTEXT = NativePackageContext('en','pl')
PIXELS = bytes(range(16))


def inputs(kind='literal', localization=None):
    image = texture(streamed=True,resource=RESOURCE,pixels=PIXELS,unity_version='2020.3.31f1')
    rows = [(5,114,ui_body(932)),(6,114,ui_body(2386)),(7,114,ui_body(1484)),(8,1,b'opaque')]
    if kind != 'standalone': rows.append((1682,28,image))
    if kind == 'literal': rows.append((1681,114,localization if localization is not None else owned('Hello {b}world{/b}')))
    asset,_,_ = fixture(rows,version=22,unity_version='2020.3.31f1')
    result = {('owned.assets' if kind=='graphics' else ASSET):BytesIO(asset)}
    if kind != 'standalone': result[RESOURCE]=BytesIO(b'GAP'+PIXELS+b'opaque tail')
    return result


def route(kind):
    if kind == 'literal': return UnboundUiLiteralPackage(),{'variant':LITERAL_VARIANT}
    if kind == 'standalone': return UnboundUiStandalonePackage(),{'variant':STANDALONE_VARIANT,'asset_file':ASSET}
    return UnboundUiGraphicsPackage(),{'variant':GRAPHICS_VARIANT,'asset_file':'owned.assets',
        'resource_files':[RESOURCE],'unity_version':'2020.3.31f1'}


def body(codec, streams, index, key, config):
    sink=BytesIO();codec.read_member(streams,index,key,sink,config,context=CONTEXT)
    return sink.getvalue()


@pytest.mark.parametrize('kind',['literal','graphics','standalone'])
def test_simultaneous_native_ui_text_image_edit_fresh_and_noop(kind):
    codec,config=route(kind);streams=inputs(kind)
    index=codec.inspect(streams,config,context=CONTEXT)
    assert len([m for m in index.members if m.key.startswith(PREFIX)])==3
    outputs={name:BytesIO()for name in streams}
    codec.rebuild(streams,index,{},outputs,config,context=CONTEXT)
    assert {n:s.getvalue()for n,s in outputs.items()}=={n:s.getvalue()for n,s in streams.items()}
    replacements={};expected={}
    for member in index.members:
        original=body(codec,streams,index,member.key,config)
        if member.key.startswith(PREFIX): fmt,cfg=UnboundInitialUi(),{'variant':UI}
        elif member.key==LOCA_KEY: fmt,cfg=UnboundI2Literals(),{'variant':TEXT}
        else:
            img=RawTextureCodec();ic={'variant':IMAGE,'unity_version':'2020.3.31f1'}
            doc=img.decode(original,ic)
            target=bytes([PIXELS[0]^0x55])+PIXELS[1:]
            replacements[member.key]=BytesIO(img.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(2,2,target)},ic))
            expected[member.key]=('image',target)
            continue
        doc=fmt.parse(original,cfg);targets={u.key:u.source+' changed'for u in doc.units}
        replacements[member.key]=BytesIO(fmt.render(doc,targets,cfg));expected[member.key]=(fmt,cfg,targets)
    outputs={name:BytesIO()for name in streams}
    codec.rebuild(streams,index,replacements,outputs,config,context=CONTEXT)
    fresh=codec.inspect(outputs,config,context=CONTEXT)
    assert [(m.key,m.name)for m in fresh.members]==[(m.key,m.name)for m in index.members]
    for member in fresh.members:
        raw=body(codec,outputs,fresh,member.key,config);target=expected[member.key]
        if target[0]=='image':
            assert decode_png_rgba(RawTextureCodec().decode(raw,ic).frames[0].png)[2]==target[1]
        else:
            fmt,cfg,changes=target
            assert {u.key:u.source for u in fmt.parse(raw,cfg).units}==changes


@pytest.mark.parametrize('bad',['opaque','controls','unknown','alias','stale','forged'])
def test_native_ui_rejects_protected_or_stale_inputs(bad):
    codec,config=route('literal');streams=inputs()
    index=codec.inspect(streams,config,context=CONTEXT)
    key=next(m.key for m in index.members if m.key.startswith(PREFIX))
    raw=body(codec,streams,index,key,config)
    changes={};outputs={name:BytesIO()for name in streams}
    if bad=='opaque':changes[key]=BytesIO(bytes([raw[0]^1])+raw[1:])
    elif bad=='controls':changes[key]=BytesIO(raw.replace(b'<b>',b'<i>'))
    elif bad=='unknown':changes['missing']=BytesIO(b'bad')
    elif bad=='alias':outputs[ASSET]=streams[ASSET]
    elif bad=='stale':
        streams[RESOURCE].seek(0);streams[RESOURCE].write(b'BAD')
    elif bad=='forged':index=replace(index,state=replace(index.state,ui=()))
    with pytest.raises(GameAssetError):codec.rebuild(streams,index,changes,outputs,config,context=CONTEXT)


def test_unknown_matching_ui_layout_is_rejected_not_silently_omitted():
    raw=ui_body(2386)+b'unknown suffix'
    asset,_,_=fixture([(1,114,raw)],version=22,unity_version='2020.3.31f1')
    codec,config=route('standalone')
    with pytest.raises(GameAssetError):codec.inspect({ASSET:BytesIO(asset)},config,context=CONTEXT)


@pytest.mark.parametrize('large_foreign_slots',[False,True])
def test_normal_sdk_all_ui_and_i2_and_image_roundtrip(tmp_path,large_foreign_slots):
    from scriptneko.formats import FormatRegistry
    from scriptneko.game_assets import GameAssetRegistry
    from scriptneko.game_assets.workspace import create_workspace, export_workspace
    from scriptneko.sdk import CodecRef, GameAssetRule, GamePackage, GameProfile, NativeFile
    codec,config=route('literal');formats=FormatRegistry();registry=GameAssetRegistry()
    registry.register_package_codec(codec);registry.register_image_codec(RawTextureCodec())
    formats.register(UnboundI2Literals());formats.register(UnboundInitialUi())
    rules=(GameAssetRule('dialogue/*.loca','dialogue',CodecRef(UnboundI2Literals.format_id,'1.0.0',{'variant':TEXT})),
        GameAssetRule('initial-ui/*.ui','dialogue',CodecRef(UnboundInitialUi.format_id,'1.0.0',{'variant':UI})),
        GameAssetRule('class-28/*.texture2d','image',CodecRef(RawTextureCodec.codec_id,'1.0.0',{'variant':IMAGE,'unity_version':'2020.3.31f1'})))
    package=GamePackage(ASSET,CodecRef(codec.codec_id,'1.0.0',config),(NativeFile(ASSET),NativeFile(RESOURCE)),rules)
    profile=GameProfile('owned:ui-package','1.0.0','Owned','Unity','Owned',(package,),source_locales=('en',))
    localization=None
    if large_foreign_slots:
        from tests.test_unbound_i2_policy import num,string,strings,boolean
        raw=bytearray(bytes(range(28))+string('owned')+boolean(0)+boolean(1)+boolean(0)+num(10))
        for ordinal in range(10):
            raw+=string(f'owned-{ordinal}')+num(0)+string('')+strings(['Hello', 'z'*900000])
            raw+=num(2)+bytes(4)+num(0)+strings([])
        raw+=boolean(0)+num(0)+string('')+num(2)
        for name,code in [('English','en'),('Polish','pl')]:raw+=string(name)+string(code)+bytes(4)
        raw+=boolean(0)+num(0)+string('')*4+num(0)*4+num(150)+num(50)
        localization=bytes(raw)
        assert len(localization)>8*1024**2
    original=inputs(localization=localization);work=create_workspace(original,profile,tmp_path/'work',registry,formats,context=CONTEXT,reserve_bytes=0)
    docs=[a for a in work.manifest['assets'] if a['kind']=='dialogue'];assert len(docs)==4
    changes={};expected={}
    for item in docs:
        fmt,cfg=(UnboundInitialUi(),{'variant':UI})if item['member_key'].startswith(PREFIX)else(UnboundI2Literals(),{'variant':TEXT})
        doc=fmt.parse((work.root/item['document_path']).read_bytes(),cfg)
        targets={u.key:u.source+' edited'for u in doc.units}
        changes[item['document_path']]=fmt.render(doc,targets,cfg)
        expected[item['member_key']]=(fmt,cfg,targets)
    image=next(a for a in work.manifest['assets'] if a['kind']=='image');frame=image['frames'][0]
    pixels=bytes([PIXELS[0]^0x66])+PIXELS[1:]
    out=export_workspace(work.root,tmp_path/'out',registry,formats,document_replacements=changes,
        image_replacements={frame['image_path']:encode_rgba_png(2,2,pixels)},reserve_bytes=0)
    with(out.root/ASSET).open('rb')as a,(out.root/RESOURCE).open('rb')as r:
        fresh=create_workspace({ASSET:a,RESOURCE:r},profile,tmp_path/'fresh',registry,formats,context=CONTEXT,reserve_bytes=0)
    for item in fresh.manifest['assets']:
        if item['kind']=='dialogue':
            fmt,cfg,targets=expected[item['member_key']]
            assert {u.key:u.source for u in fmt.parse((fresh.root/item['document_path']).read_bytes(),cfg).units}==targets
        else:assert decode_png_rgba((fresh.root/item['frames'][0]['image_path']).read_bytes())[2]==pixels


def test_source_map_substitution_in_batch_callback_rejected():
    codec,config=route('literal');streams=inputs();index=codec.inspect(streams,config,context=CONTEXT)
    key=next(m.key for m in index.members if m.key.startswith(PREFIX))
    class Output:
        def __enter__(self):
            streams[RESOURCE]=BytesIO(streams[RESOURCE].getvalue())
            return BytesIO()
        def __exit__(self,*args):return False
    with pytest.raises(GameAssetError):codec.read_members(streams,index,(key,),lambda key:Output(),config,context=CONTEXT)


def test_single_level_archive_normal_sdk_roundtrip(tmp_path):
    from plugins.vn_unity_container.unbound_ui_package import UnboundUiStandaloneArchive
    from scriptneko.sdk import profile_from_dict
    from scriptneko.game_assets import GameAssetRegistry
    from scriptneko.formats import FormatRegistry
    from scriptneko.game_assets.workspace import create_workspace,export_workspace
    adapter=UnboundUiStandaloneArchive();assets=GameAssetRegistry();assets.register_archive_codec(adapter)
    formats=FormatRegistry();formats.register(UnboundInitialUi())
    cfg={'variant':STANDALONE_VARIANT,'asset_file':ASSET}
    profile=profile_from_dict({'profile_id':'owned:single-ui','version':'1.0.0','name':'Owned','engine':'Unity',
        'edition':'Owned','source_locales':['en'],'sources':[{'name':ASSET,
        'archive':{'codec_id':adapter.codec_id,'version':'1.0.0','config':cfg},
        'rules':[{'pattern':'initial-ui/*.ui','kind':'dialogue','codec':{
        'codec_id':UnboundInitialUi.format_id,'version':'1.0.0','config':{'variant':UI}}}]}]})
    imported=create_workspace(inputs('standalone'),profile,tmp_path/'work',assets,formats,context=CONTEXT,reserve_bytes=0)
    assert len(imported.manifest['assets'])==3
    targets={};expected={}
    for item in imported.manifest['assets']:
        d=formats.parse(UnboundInitialUi.format_id,(imported.root/item['document_path']).read_bytes(),{'variant':UI})
        changes={u.key:u.source+' changed'for u in d.units}
        targets[item['document_path']]=formats.render(d,changes,{'variant':UI});expected[item['member_key']]=changes
    output=export_workspace(imported.root,tmp_path/'out',assets,formats,document_replacements=targets,reserve_bytes=0)
    with (output.root/ASSET).open('rb')as source:
        fresh=create_workspace({ASSET:source},profile,tmp_path/'fresh',assets,formats,context=CONTEXT,reserve_bytes=0)
    for item in fresh.manifest['assets']:
        d=formats.parse(UnboundInitialUi.format_id,(fresh.root/item['document_path']).read_bytes(),{'variant':UI})
        assert {u.key:u.source for u in d.units}==expected[item['member_key']]
