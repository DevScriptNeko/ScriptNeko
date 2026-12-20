"""Independent compact/plain route keeps native wire and opaque invariants."""
from io import BytesIO
from struct import pack_into
from dataclasses import replace
from zlib import crc32
import pytest

from plugins.vn_hunex_pc.compact_package import CompactHuneX,VARIANT,relocated_record,transport_opaque
from plugins.vn_hunex_pc.complete_package import COMMON,VOLUMES,table,body
from plugins.vn_hunex_pc.hpb import Row
from plugins.vn_hunex_pc.hgtc_growth import HgtcGrowingRgba,VARIANT as IMAGE
from plugins.vn_hunex_pc.hfnt import HfntPal4,VARIANT as FONT
from plugins.vn_hunex_pc.ui_dialogue import HeseUiTables,VARIANT as UI
from plugins.vn_hunex_pc.dialogue import HeseDialogue,VARIANT as STORY
from plugins.vn_hunex_pc import hlzs
from scriptneko.sdk import GameAssetError,encode_rgba_png,decode_png_rgba
from tests import test_hunex_complete_package as base

CONFIG={'variant':VARIANT,'script_file':'data/script_eng.heslnk'}
CONTEXT=base.CONTEXT


def projected(codec,sources,index,key):
    output=BytesIO();codec.read_member(sources,index,key,output,CONFIG,context=CONTEXT)
    return output.getvalue()


def test_complete_compact_mixed_edit_native_fresh_and_every_source_noop():
    inputs=base.sources();codec=CompactHuneX();index=codec.inspect(inputs,CONFIG,context=CONTEXT)
    assert index.codec_id==codec.codec_id
    noop={name:BytesIO()for name in inputs};codec.rebuild(inputs,index,{},noop,CONFIG,context=CONTEXT)
    assert{n:s.getvalue()for n,s in noop.items()}=={n:s.getvalue()for n,s in inputs.items()}
    changes={};expected={}
    for member in index.members:
        raw=projected(codec,inputs,index,member.key)
        if member.state.kind in('story','ui'):
            fmt,cfg=(HeseDialogue(),{'variant':STORY})if member.state.kind=='story'else(HeseUiTables(),{'variant':UI})
            doc=fmt.parse(raw,cfg);targets={u.key:'Bcdef Bcd'for u in doc.units}
            changed=fmt.render(doc,targets,cfg);expected[member.key]=(fmt,cfg,targets)
        else:
            img,cfg=(HfntPal4(),{'variant':FONT})if member.state.kind=='font'else(HgtcGrowingRgba(),{'variant':IMAGE})
            doc=img.decode(raw,cfg);targets={};pixels={}
            for frame in doc.frames:
                rgba=bytes((12,12,12,151))*(frame.width*frame.height)
                targets[frame.frame_id]=encode_rgba_png(frame.width,frame.height,rgba);pixels[frame.frame_id]=rgba
            changed=img.encode(doc,targets,cfg);expected[member.key]=(img,cfg,pixels)
        changes[member.key]=BytesIO(changed)
    outputs={n:BytesIO()for n in inputs};codec.rebuild(inputs,index,changes,outputs,CONFIG,context=CONTEXT)
    fresh=codec.inspect(outputs,CONFIG,context=CONTEXT)
    assert[(m.key,m.name)for m in fresh.members]==[(m.key,m.name)for m in index.members]
    for member in fresh.members:
        raw=projected(codec,outputs,fresh,member.key);fmt,cfg,target=expected[member.key]
        if member.state.kind in('story','ui'):assert{u.key:u.source for u in fmt.parse(raw,cfg).units}==target
        else:assert{f.frame_id:decode_png_rgba(f.png)[2]for f in fmt.decode(raw,cfg).frames}==target
    common=outputs[COMMON].getvalue();outer={r.name:r for r in table(common,len(common),True)}
    for group,name in VOLUMES.items():
        directory=body(BytesIO(common),outer[group]);rows=table(directory,len(outputs[name].getvalue()),False)
        assert all(row.expanded==0 and row.expanded_crc==0 for row in rows)
    nested=body(outputs[VOLUMES['data']],table(body(BytesIO(common),outer['data']),len(outputs[VOLUMES['data']].getvalue()),False)[0])
    faces=next(r for r in table(nested,len(nested),True)if r.name=='faces')
    assert body(BytesIO(nested),faces)==b'FACE'+bytes(28)


def test_real_normal_sdk_four_source_graph_uses_compact_codec(monkeypatch,tmp_path):
    # Reuse the actual SDK contract fixture, changing only its real package
    # implementation/configuration. No format or SDK operation is mocked.
    monkeypatch.setattr(base,'CompleteHuneX',CompactHuneX)
    monkeypatch.setattr(base,'CONFIG',CONFIG)
    base.test_normal_sdk_four_source_noop_and_mixed_fresh_roundtrip(tmp_path)


def test_sparse_unsigned_offset_above_2GiB_without_large_allocation():
    raw=base.texture(0x04000000,bytes((1,2,3,255))*2)
    directory,small=base.hpac([('owned',raw,False)],False)
    directory=bytearray(directory);offset=0x80000040
    row=table(bytes(directory),len(small),False)[0]
    relocated_record(directory,row,offset)
    relocated=table(bytes(directory),offset+len(raw),False)[0]
    class SparseNative:
        def __init__(self):self.pos=0
        def seek(self,position,whence=0):
            self.pos=position if whence==0 else self.pos+position if whence==1 else offset+len(raw)+position
            return self.pos
        def read(self,size):
            assert self.pos==offset and size==len(raw)
            self.pos+=size;return raw
    assert relocated.offset==offset and body(SparseNative(),relocated)==raw
    with pytest.raises(GameAssetError):relocated_record(directory,row,2**32-32)


def test_nonzero_compressed_header_or_trailer_cannot_change_representation():
    native=b'owned native payload'
    original=hlzs.pack(native,b'HLZS'+bytes(12)+b'opaque-header-16')+b'opaque-trailer'
    row=Row('owned',0,len(original),len(native),crc32(original),crc32(native),32)
    with pytest.raises(GameAssetError,match='Nonzero HLZS transport metadata'):
        transport_opaque(original,row)
    zero=hlzs.pack(native,b'HLZS'+bytes(28))+bytes(13)
    assert transport_opaque(zero,replace(row,stored=len(zero)))==bytes(29)


def test_package_rejects_nonzero_transport_metadata_before_any_output():
    inputs=base.sources();common=bytearray(inputs[COMMON].getvalue())
    outer={r.name:r for r in table(bytes(common),len(common),True)}
    metadata=bytearray(body(BytesIO(common),outer['adv']))
    volume=bytearray(inputs[VOLUMES['adv']].getvalue());row=table(bytes(metadata),len(volume),False)[0]
    volume[row.offset+16]=1
    pack_into('<I',metadata,row.record+16,crc32(volume[row.offset:row.offset+row.stored]))
    root=outer['adv'];common[root.offset:root.offset+root.stored]=metadata
    pack_into('<I',common,root.record+16,crc32(metadata))
    inputs[COMMON]=BytesIO(bytes(common));inputs[VOLUMES['adv']]=BytesIO(bytes(volume))
    codec=CompactHuneX();index=codec.inspect(inputs,CONFIG,context=CONTEXT)
    member=next(m for m in index.members if m.state.kind=='image'and m.state.group=='adv')
    img=HgtcGrowingRgba();cfg={'variant':IMAGE};doc=img.decode(projected(codec,inputs,index,member.key),cfg)
    changed=img.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(2,1,bytes((1,3,5,8))*2)},cfg)
    outputs={n:BytesIO()for n in inputs}
    with pytest.raises(GameAssetError,match='Nonzero HLZS transport metadata'):
        codec.rebuild(inputs,index,{member.key:BytesIO(changed)},outputs,CONFIG,context=CONTEXT)
    assert all(not stream.getvalue()for stream in outputs.values())


def test_name_entry_package_guard_preserves_all_functional_keyboard_entries():
    from tests.test_hunex_name_entry_labels import fixture
    from plugins.vn_hunex_pc.ui_name_labels import HeseNameEntryLabels,VARIANT as LABELS
    from plugins.vn_hunex_pc.complete_package import Binding
    raw=fixture();binding=Binding('ui','data',(),'ui/data/nameentry_eng/dialog_name_eng.hese',len(raw))
    labels=HeseNameEntryLabels();cfg={'variant':LABELS};doc=labels.parse(raw,cfg)
    good=labels.render(doc,{u.key:u.source+' def'for u in doc.units},cfg)
    codec=CompactHuneX();codec.canonical(binding,raw,good)
    generic=HeseUiTables();full=generic.parse(raw,{'variant':UI})
    bad=generic.render(full,{'ui-0006-run-000':'def'},{'variant':UI})
    with pytest.raises(GameAssetError,match='keyboard'):
        codec.canonical(binding,raw,bad)


def test_compact_preserves_opaque_metadata_and_nonzero_alignment_gaps():
    image=base.texture(0x04000000,bytes((1,2,3,255))*2)
    nested=bytearray(base.hpac([('picture',image,False),('faces',b'FACE'+bytes(28),False)]))
    rows=table(bytes(nested),len(nested),True)
    left,right=rows[0].offset+rows[0].stored,rows[1].offset
    assert right-left>=8
    nested[left:left+8]=b'OPAQUE!!';pack_into('<I',nested,rows[0].record+24,0x12345678)
    inputs=base.sources();oldcommon=inputs[COMMON].getvalue();oldouter={r.name:r for r in table(oldcommon,len(oldcommon),True)}
    adv_meta=body(BytesIO(oldcommon),oldouter['adv'])
    data_meta,data=base.hpac([('nested',bytes(nested),True)],False)
    common=base.hpac([('adv',adv_meta,False),('data',data_meta,False),('dialog',image,False)])
    inputs[COMMON]=BytesIO(common);inputs[VOLUMES['data']]=BytesIO(data)
    codec=CompactHuneX();index=codec.inspect(inputs,CONFIG,context=CONTEXT)
    member=next(m for m in index.members if m.state.kind=='image'and m.state.group=='data')
    img=HgtcGrowingRgba();cfg={'variant':IMAGE};doc=img.decode(projected(codec,inputs,index,member.key),cfg)
    changed=img.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(2,1,bytes((12,13,14,15))*2)},cfg)
    outputs={n:BytesIO()for n in inputs};codec.rebuild(inputs,index,{member.key:BytesIO(changed)},outputs,CONFIG,context=CONTEXT)
    newcommon=outputs[COMMON].getvalue();outer={r.name:r for r in table(newcommon,len(newcommon),True)}
    directory=body(BytesIO(newcommon),outer['data']);parent=table(directory,len(outputs[VOLUMES['data']].getvalue()),False)[0]
    native=body(outputs[VOLUMES['data']],parent);newrows=table(native,len(native),True)
    assert b'OPAQUE!!'in native
    assert native[newrows[0].record+24:newrows[0].record+28]==bytes(nested[rows[0].record+24:rows[0].record+28])
    assert body(BytesIO(native),newrows[1])==b'FACE'+bytes(28)


def test_forecast_rejects_overflow_before_writing_any_output(monkeypatch):
    import plugins.vn_hunex_pc.compact_package as module
    inputs=base.sources();codec=CompactHuneX();index=codec.inspect(inputs,CONFIG,context=CONTEXT)
    member=next(m for m in index.members if m.state.kind=='font')
    img=HfntPal4();cfg={'variant':FONT};doc=img.decode(projected(codec,inputs,index,member.key),cfg)
    changed=img.encode(doc,{doc.frames[0].frame_id:encode_rgba_png(4,2,bytes((3,3,3,100))*8)},cfg)
    outputs={n:BytesIO()for n in inputs};monkeypatch.setattr(module,'MAX_VOLUME',32)
    with pytest.raises(GameAssetError,match='uint32 4GiB'):
        codec.rebuild(inputs,index,{member.key:BytesIO(changed)},outputs,CONFIG,context=CONTEXT)
    assert all(not stream.getvalue()for stream in outputs.values())


@pytest.mark.parametrize('kind',['stale','forged','alias','unknown','protected'])
def test_compact_rejects_source_and_replacement_forgery(kind):
    inputs=base.sources();codec=CompactHuneX();index=codec.inspect(inputs,CONFIG,context=CONTEXT)
    outputs={n:BytesIO()for n in inputs};changes={}
    if kind=='stale':inputs[VOLUMES['adv']].seek(0);inputs[VOLUMES['adv']].write(b'!')
    elif kind=='forged':index=replace(index,state=replace(index.state,charset=b'bad'))
    elif kind=='alias':outputs[COMMON]=inputs[COMMON]
    elif kind=='unknown':changes['missing']=BytesIO(b'bad')
    else:
        member=next(m for m in index.members if m.state.kind=='image');raw=bytearray(projected(codec,inputs,index,member.key))
        raw[15]=1;changes[member.key]=BytesIO(bytes(raw))
    with pytest.raises(GameAssetError):codec.rebuild(inputs,index,changes,outputs,CONFIG,context=CONTEXT)
