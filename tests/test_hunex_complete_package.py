"""Owned HPAC/HPB/HESL fixtures; no game assets or implementation copied."""
from io import BytesIO
from struct import pack,pack_into
from zlib import crc32
from dataclasses import replace
import pytest

from plugins.vn_hunex_pc import hlzs,hgtc,dialogue
from plugins.vn_hunex_pc.complete_package import CompleteHuneX,VARIANT,COMMON,VOLUMES,table,body
from plugins.vn_hunex_pc import hlzs_complete
from plugins.vn_hunex_pc.hfnt import HfntPal4,VARIANT as HFNT
from tests.test_hunex_pc_codecs import texture
from tests.test_hunex_hfnt import fixture as font
from scriptneko.sdk import NativePackageContext,GameAssetError,decode_png_rgba,encode_rgba_png

CONFIG={'variant':VARIANT,'script_file':'data/script_eng.heslnk'}
CONTEXT=NativePackageContext('en','pl')


def hpac(members,embedded=True):
    names=b''.join(name.encode()+b'\0'for name,_,_ in members)
    names_at=32+len(members)*32;header=(names_at+len(names)+63)&~63
    metadata=bytearray(header);metadata[:32]=pack('<8I',0x43415048,0x1000,len(members),header,names_at,0,0,0)
    metadata[names_at:names_at+len(names)]=names
    payload=bytearray(metadata if embedded else b'')
    for i,(name,native,compressed)in enumerate(members):
        stored=hlzs.pack(native,b'HLZS'+bytes(28))if compressed else native
        offset=(len(payload)+63)&~63;payload.extend(bytes(offset-len(payload)));payload.extend(stored)
        pack_into('<8I',metadata,32+i*32,i+1,offset,len(stored),len(native)if compressed else 0,
                  crc32(stored),crc32(native)if compressed else 0,0,0)
    if embedded:payload[:header]=metadata;return bytes(payload)
    return bytes(metadata),bytes(payload)


def story():
    glyphs=b'ABcdef '
    csb=b'CSB\0\0\0\1\0'+pack('<I',len(glyphs))+bytes(20)+b''.join(bytes((g,))+bytes(5)for g in glyphs)
    csb+=bytes(-len(csb)%32)
    head=b'HESE\0\0\1\0\x40\0\0\0\0\0\0\0'+pack('<I',1)+bytes(44)
    native=head+dialogue.SPEAKER+pack('<2H',0x8000,0)+dialogue.MESSAGE+pack('<I4H',2,0x8001,0x8002,0x8003,0)+pack('<I',0x80000001)
    native+=bytes(-len(native)%32)
    names=b'charset\0owned_scene\0';names_at=48+2*16;start=(names_at+len(names)+31)&~31
    raw=bytearray(start);raw[:8]=b'HESL\0\0\1\0'
    pack_into('<2I',raw,8,2,max(len(csb),len(native)));pack_into('<2I',raw,32,names_at,start)
    raw[names_at:names_at+len(names)]=names
    for i,(name,blob)in enumerate([('charset',csb),('owned_scene',native)]):
        offset=len(raw);pack_into('<4I',raw,48+i*16,123+i,offset,len(blob),0);raw.extend(blob)
    return bytes(raw)


def sources():
    image=texture(0x04000000,b'\x01\x02\x03\xff\x04\x05\x06\xff')
    adv,advdata=hpac([('background',image,True)],False)
    nested=hpac([('picture',image,False),('font',font(),False),('faces',b'FACE'+bytes(28),False),
                 ('dialog_test_eng',ui(),False),('dialog_test_spa',ui(),True)])
    data,datadata=hpac([('nested',nested,True)],False)
    common=hpac([('adv',adv,False),('data',data,False),('dialog',image,False),
                 ('dialog_common_eng',ui(),False),('dialog_common_jpn',ui(),False)])
    return{COMMON:BytesIO(common),VOLUMES['adv']:BytesIO(advdata),VOLUMES['data']:BytesIO(datadata),CONFIG['script_file']:BytesIO(story())}


def ui():
    raw=bytearray(96);raw[:8]=b'HESE\0\0\1\0';pack_into('<II',raw,8,96,1)
    pack_into('<I',raw,64,8);raw.extend(b'PROGRAM!'+pack('<4H',0x8001,0x8002,0x8003,0))
    raw.extend(bytes(-len(raw)%32));return bytes(raw)


def projected(codec,inputs,index,key):
    target=BytesIO();codec.read_member(inputs,index,key,target,CONFIG,context=CONTEXT);return target.getvalue()


def test_complete_native_noop_mixed_text_images_fonts_and_opaque_sibling():
    codec=CompleteHuneX();inputs=sources();index=codec.inspect(inputs,CONFIG,context=CONTEXT)
    assert len(index.members)==7
    assert len([v for v in index.state.ignored if v[1]=='foreign UI locale retained opaque'])==2
    outputs={n:BytesIO()for n in inputs};codec.rebuild(inputs,index,{},outputs,CONFIG,context=CONTEXT)
    assert{n:s.getvalue()for n,s in outputs.items()}=={n:s.getvalue()for n,s in inputs.items()}
    changes={};expected={}
    from plugins.vn_hunex_pc.hgtc_growth import HgtcGrowingRgba,VARIANT as IMAGE
    for member in index.members:
        raw=projected(codec,inputs,index,member.key)
        if member.state.kind in('story','ui'):
            if member.state.kind=='story':fmt=dialogue.HeseDialogue();cfg={'variant':dialogue.VARIANT}
            else:
                from plugins.vn_hunex_pc.ui_dialogue import HeseUiTables,VARIANT as UI
                fmt=HeseUiTables();cfg={'variant':UI}
            doc=fmt.parse(raw,cfg)
            target={u.key:'Bcdef Bcd'for u in doc.units};new=fmt.render(doc,target,cfg)
            expected[member.key]=('text',fmt,cfg,target)
        else:
            img,cfg=(HfntPal4(),{'variant':HFNT})if member.state.kind=='font'else(HgtcGrowingRgba(),{'variant':IMAGE})
            doc=img.decode(raw,cfg);edits={};frames={}
            for frame in doc.frames:
                rgba=bytes((12,12,12,200))*(frame.width*frame.height)
                edits[frame.frame_id]=encode_rgba_png(frame.width,frame.height,rgba);frames[frame.frame_id]=rgba
            new=img.encode(doc,edits,cfg);expected[member.key]=(img,cfg,frames)
        changes[member.key]=BytesIO(new)
    outputs={n:BytesIO()for n in inputs};codec.rebuild(inputs,index,changes,outputs,CONFIG,context=CONTEXT)
    fresh=codec.inspect(outputs,CONFIG,context=CONTEXT)
    assert[(m.key,m.name)for m in fresh.members]==[(m.key,m.name)for m in index.members]
    for member in fresh.members:
        raw=projected(codec,outputs,fresh,member.key);target=expected[member.key]
        if target[0]=='text':assert{u.key:u.source for u in target[1].parse(raw,target[2]).units}==target[3]
        else:
            img,cfg,frames=target;assert{f.frame_id:decode_png_rgba(f.png)[2]for f in img.decode(raw,cfg).frames}==frames
    # Foreign/unrecognized FACE sibling is still exactly present in the
    # selected nested HPAC after other children were appended.
    common=outputs[COMMON].getvalue();outer={r.name:r for r in table(common,len(common),True)}
    directory=body(BytesIO(common),outer['data']);rows=table(directory,len(outputs[VOLUMES['data']].getvalue()),False)
    native=body(outputs[VOLUMES['data']],rows[0]);face=next(r for r in table(native,len(native),True)if r.name=='faces')
    assert body(BytesIO(native),face)==b'FACE'+bytes(28)


@pytest.mark.parametrize('kind',['stale','forged','alias','unknown','protected','locale'])
def test_native_package_refuses_invalid_edits_and_snapshots(kind):
    codec=CompleteHuneX();inputs=sources();index=codec.inspect(inputs,CONFIG,context=CONTEXT)
    changes={};outputs={n:BytesIO()for n in inputs};context=CONTEXT
    if kind=='stale':inputs[VOLUMES['adv']].seek(0);inputs[VOLUMES['adv']].write(b'!')
    elif kind=='forged':index=replace(index,state=replace(index.state,charset=b'bad'))
    elif kind=='alias':outputs[COMMON]=inputs[COMMON]
    elif kind=='unknown':changes['missing']=BytesIO(b'bad')
    elif kind=='protected':
        image=next(m for m in index.members if m.state.kind=='image');raw=projected(codec,inputs,index,image.key)
        altered=bytearray(raw);altered[15]=1;changes[image.key]=BytesIO(bytes(altered))
    else:context=NativePackageContext('ja','pl')
    with pytest.raises(GameAssetError):
        codec.rebuild(inputs,index,changes,outputs,CONFIG,context=context)


def test_scoped_hlzs_preserves_opaque_header_and_original_trailer():
    native=b'owned data'*20;original=hlzs.pack(native,b'HLZS'+bytes(12)+b'opaque-header-16!')+b'opaque-trailer'
    changed=b'longer changed native data'*50
    stored=hlzs_complete.pack(changed,original)
    assert stored[16:32]==original[16:32]and stored.endswith(b'opaque-trailer')
    assert hlzs_complete.unpack(stored,len(changed))==changed


def test_large_compressed_chunks_and_native_reads_stay_below_sdk_io_bound():
    from plugins.vn_hunex_pc.complete_package import stored_member
    from plugins.vn_hunex_pc.hpb import Row
    raw=b'owned123'*(9*1024**2//8)
    original=hlzs.pack(b'owned',b'HLZS'+bytes(28))
    chunks=list(hlzs_complete.pack_chunks(raw,original))
    assert max(map(len,chunks))<=8*1024**2
    class BoundedRead(BytesIO):
        def read(self,size=-1):
            assert 0<=size<=8*1024**2
            return super().read(size)
    stored=b''.join(chunks)
    row=Row('owned',0,len(stored),len(raw),crc32(stored),crc32(raw),0)
    assert stored_member(BoundedRead(stored),row)==stored


def test_native_uint32_append_limit_is_enforced(monkeypatch):
    import plugins.vn_hunex_pc.complete_package as module
    codec=CompleteHuneX();inputs=sources();index=codec.inspect(inputs,CONFIG,context=CONTEXT)
    image=next(m for m in index.members if m.state.kind=='image'and m.state.group=='data')
    from plugins.vn_hunex_pc.hgtc_growth import HgtcGrowingRgba,VARIANT as IMAGE
    img=HgtcGrowingRgba();cfg={'variant':IMAGE};doc=img.decode(projected(codec,inputs,index,image.key),cfg)
    raw=img.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(2,1,bytes((9,8,7,255))*2)},cfg)
    limit=max(len(inputs[name].getvalue())for name in VOLUMES.values())+16
    monkeypatch.setattr(module,'MAX_VOLUME',limit)
    with pytest.raises(GameAssetError,match='uint32 4GiB'):
        codec.rebuild(inputs,index,{image.key:BytesIO(raw)},{n:BytesIO()for n in inputs},CONFIG,context=CONTEXT)


def test_normal_sdk_four_source_noop_and_mixed_fresh_roundtrip(tmp_path):
    from scriptneko.formats import FormatRegistry
    from scriptneko.game_assets import GameAssetRegistry
    from scriptneko.game_assets.workspace import create_workspace,export_workspace
    from scriptneko.sdk import CodecRef,GameAssetRule,GamePackage,GameProfile,NativeFile
    from plugins.vn_hunex_pc.hgtc_growth import HgtcGrowingRgba,VARIANT as IMAGE
    from plugins.vn_hunex_pc.ui_dialogue import HeseUiTables,VARIANT as UI
    registry,formats=GameAssetRegistry(),FormatRegistry();codec=CompleteHuneX()
    registry.register_package_codec(codec);registry.register_image_codec(HgtcGrowingRgba());registry.register_image_codec(HfntPal4())
    formats.register(dialogue.HeseDialogue());formats.register(HeseUiTables())
    inputs=sources();rules=(GameAssetRule('story/*.hese','dialogue',CodecRef(dialogue.ID,'1.0.0',{'variant':dialogue.VARIANT})),
        GameAssetRule('ui/*.hese','dialogue',CodecRef(HeseUiTables.format_id,'1.0.0',{'variant':UI})),
        GameAssetRule('images/*.hgtc','image',CodecRef(HgtcGrowingRgba.codec_id,'1.0.0',{'variant':IMAGE})),
        GameAssetRule('fonts/*.hfnt','image',CodecRef(HfntPal4.codec_id,'1.0.0',{'variant':HFNT})))
    package=GamePackage(COMMON,CodecRef(codec.codec_id,'1.0.0',CONFIG),tuple(NativeFile(n)for n in inputs),rules)
    profile=GameProfile('owned:hunex-complete','1.0.0','Owned','HuneX','Owned',(package,),source_locales=('en',))
    work=create_workspace(inputs,profile,tmp_path/'work',registry,formats,context=CONTEXT,reserve_bytes=0)
    assert len(work.manifest['assets'])==7
    noop=export_workspace(work.root,tmp_path/'noop',registry,formats,reserve_bytes=0)
    assert all((noop.root/n).read_bytes()==s.getvalue()for n,s in inputs.items())
    documents={};images={};expected_docs={};expected_images={}
    for asset in work.manifest['assets']:
        if asset['kind']=='dialogue':
            fmt,cfg=(HeseUiTables(),{'variant':UI})if asset['member_key'].startswith('ui-')else(dialogue.HeseDialogue(),{'variant':dialogue.VARIANT})
            doc=fmt.parse((work.root/asset['document_path']).read_bytes(),cfg)
            targets={u.key:'Bcdef Bcd'for u in doc.units}
            documents[asset['document_path']]=fmt.render(doc,targets,cfg);expected_docs[asset['member_key']]=(fmt,cfg,targets)
        else:
            for frame in asset['frames']:
                w,h,_=decode_png_rgba((work.root/frame['image_path']).read_bytes());rgba=bytes((12,12,12,128))*(w*h)
                images[frame['image_path']]=encode_rgba_png(w,h,rgba);expected_images[(asset['member_key'],frame['frame_id'])]=rgba
    out=export_workspace(work.root,tmp_path/'edited',registry,formats,document_replacements=documents,image_replacements=images,reserve_bytes=0)
    from contextlib import ExitStack
    with ExitStack()as stack:
        native={n:stack.enter_context((out.root/n).open('rb'))for n in inputs}
        fresh=create_workspace(native,profile,tmp_path/'fresh',registry,formats,context=CONTEXT,reserve_bytes=0)
    for asset in fresh.manifest['assets']:
        if asset['kind']=='dialogue':
            fmt,cfg,targets=expected_docs[asset['member_key']]
            assert{u.key:u.source for u in fmt.parse((fresh.root/asset['document_path']).read_bytes(),cfg).units}==targets
        else:
            for frame in asset['frames']:assert decode_png_rgba((fresh.root/frame['image_path']).read_bytes())[2]==expected_images[(asset['member_key'],frame['frame_id'])]
