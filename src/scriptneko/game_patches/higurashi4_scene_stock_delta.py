# SPDX-License-Identifier: GPL-3.0-only
"""Stock-dependent v2 transport for one Ch.4 Unity label and streamed-image scope."""
from struct import pack_into, unpack_from

from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.sdk import FormatError, GameAssetError

ASSET='HigurashiEp04_Data/sharedassets0.assets'
SIDECAR=ASSET+'.resS'


PROFILE=('profile_higurashi4_scene_labels:steam-en-compiled-menu-streamed','1.1.0')
COMPACT=('profile_higurashi4_scene_labels:steam-en-compiled-menu-streamed-stock-relative','1.2.0')
STORY='HigurashiEp04_Data/StreamingAssets/CompiledScripts/omake_04.mg'
STOCK={
    ASSET:(13_145_896,'3f0c8675bcc6bce45695bded1a0d37369cc410399b561c285376ff57b0c2a744'),
    SIDECAR:(86_012_744,'aba8339e7b8043a2fbe8dec65ecc1fdc2e2a486259877d18c57c0a839a5cce91'),
    STORY:(81_437,'91e7029ee96d1bed5430e4562c3711ba1356cb6e3414ff0524ec76460582d9a7'),
}
TEXTURE=26
PIXEL_POSITION=53_892_140
PIXEL_COUNT=77_478
STREAM_INFO_OFFSET=80


def require(condition,message):
    if not condition:
        raise ValueError(message)


def applies(profile,item):
    identity=profile.get('profile_id'),profile.get('version')
    return (item['name']==item['path'] and
            (identity in (PROFILE,COMPACT) and item['name'] in (ASSET,SIDECAR)
             or identity==COMPACT and item['name']==STORY))


def exact(stream,position,count):
    stream.seek(position)
    data=stream.read(count)
    require(len(data)==count,'The bounded Ch.4 source extent is truncated')
    return data


def same_prefix(before,after,start,length,check):
    for offset in range(0,length,1024**2):
        check()
        count=min(1024**2,length-offset)
        require(exact(before,start+offset,count)==exact(after,start+offset,count),
                'A stock Unity prefix outside the approved metadata fields changed')


def object_raw(codec,source,index,record):
    return codec.read(source,index.state.data_offset+record.relative_offset,record.size)


def archive_spans(original,target,stock_size,output_size,check):
    from plugins.vn_higurashi4_unity.native import SCFG, V15StockArchive
    from plugins.vn_higurashi4_scene_labels import combined as c

    require(stock_size<output_size<=stock_size+64*1024,'The exact Ch.4 label and texture directory growth exceeds its scope')
    codec=V15StockArchive()
    before=codec.inspect(original,SCFG)
    after=codec.inspect(target,SCFG)
    layout=before.state
    require(layout.data_offset==after.state.data_offset==c.EDITION.data_offset
            and after.state.size==output_size and before.state.size==stock_size,
            'The exact Ch.4 serialized boundary differs')
    same_prefix(original,target,layout.data_offset,stock_size-layout.data_offset,check)
    prefix=bytearray(layout.prefix)
    pack_into('>I',prefix,4,output_size)
    cursor=stock_size
    changed=set()
    for old,new in zip(before.members,after.members,strict=True):
        check()
        previous,next_=old.state,new.state
        require(old.key==new.key and old.name==new.name,'A Ch.4 serialized member identity changed')
        if previous==next_:
            continue
        value=previous.path_id
        require(value in c.LABELS or value==TEXTURE,'An unapproved Ch.4 object changed')
        require((previous.ordinal,previous.path_id,previous.class_id,previous.type_id,
                 previous.offset_field,previous.size_field)==
                (next_.ordinal,next_.path_id,next_.class_id,next_.type_id,next_.offset_field,next_.size_field),
                'A Ch.4 native object directory field changed')
        physical=layout.data_offset+next_.relative_offset
        padding=(-(cursor-layout.data_offset))%8
        require(physical==cursor+padding and exact(target,cursor,padding)==bytes(padding),
                'An unexplained extent occurs in the Ch.4 appended object group')
        prior=object_raw(codec,original,before,previous)
        edited=object_raw(codec,target,after,next_)
        if value==TEXTURE:
            expected=bytearray(prior)
            require(unpack_from('<II',expected,STREAM_INFO_OFFSET)==(PIXEL_POSITION,PIXEL_COUNT),
                    'The stock source texture donor differs')
            pack_into('<I',expected,STREAM_INFO_OFFSET,STOCK[SIDECAR][0])
            require(edited==expected,'Only the exact stock streamed texture offset can change')
        else:
            en,ja=c.fields(prior,c.EDITION)
            revised_en,revised_ja=c.fields(edited,c.EDITION)
            require(edited[:32]==prior[:32] and revised_en!=en and revised_ja==ja,
                    'Only the authorized English TextRefresher string can change')
        pack_into('<I',prefix,previous.offset_field,next_.relative_offset)
        pack_into('<I',prefix,previous.size_field,next_.size)
        cursor=physical+next_.size
        changed.add(value)
    require(changed and cursor==output_size and prefix==after.state.prefix,
            'The Ch.4 directory or append bytes do not match the verified edits')
    return [(layout.data_offset,layout.data_offset,stock_size-layout.data_offset)]


def sidecar_spans(original,target,stock_size,output_size,check):
    require(output_size==stock_size+PIXEL_COUNT,'Only one exact uncompressed Ch.4 streamed texture can be appended')
    same_prefix(original,target,0,stock_size,check)
    stock=exact(original,PIXEL_POSITION,PIXEL_COUNT)
    edited=exact(target,stock_size,PIXEL_COUNT)
    require(stock!=edited,'The approved Ch.4 texture data was not changed')
    unchanged=[]
    previous=0
    for index,(before,after) in enumerate(zip(stock,edited,strict=True)):
        if before!=after:
            if index-previous>=64:
                unchanged.append((PIXEL_POSITION+previous,stock_size+previous,index-previous))
            previous=index+1
    if PIXEL_COUNT-previous>=64:
        unchanged.append((PIXEL_POSITION+previous,stock_size+previous,PIXEL_COUNT-previous))
    return [(0,0,stock_size),*unchanged]


def compiled_spans(original,target,stock_size,output_size,check):
    from plugins.vn_higurashi_stock_comments.adapter import StockCommentSpeakers

    require(output_size==stock_size,'Use one same-encoded-width Ch.4 authored script edit')
    check()
    native,edited=(exact(stream,0,stock_size) for stream in (original,target))
    adapter=StockCommentSpeakers()
    config={'app':'526490','script':'omake_04.mg','language':'en'}
    before=adapter.parse(native,config)
    after=adapter.parse(edited,config)
    require(len(before.units)==len(after.units) and before.state.origin==after.state.origin
            and before.state.length==after.state.length and before.state.pointers==after.state.pointers
            and [(span.start,span.end) for span in before.state.spans]
            ==[(span.start,span.end) for span in after.state.spans],
            'The compact MGSC instruction and pointer layout changed')
    changed=[]
    for a,b in zip(before.units,after.units,strict=True):
        require((a.key,a.speaker)==(b.key,b.speaker),'A native authored speaker relationship changed')
        if a.source!=b.source:
            changed.append((a,b))
    require(len(changed)==1 and bool(changed[0][0].speaker),
            'The compact Ch.4 script admits one source-named edit')
    old,new=changed[0]
    require(len(old.source.encode('utf-8'))==len(new.source.encode('utf-8'))
            and adapter.render(before,{old.key:new.source},config)==edited,
            'The compact script differs from the native same-width renderer')
    japanese={**config,'language':'ja'}
    require(adapter.parse(native,japanese).units==adapter.parse(edited,japanese).units,
            'The compact script changed a Japanese field')
    first=next(i for i,(x,y) in enumerate(zip(native,edited,strict=True)) if x!=y)
    after_last=len(native)-next(i for i,(x,y) in enumerate(zip(reversed(native),reversed(edited),strict=True)) if x!=y)
    return [extent for extent in ((0,0,first),(after_last,after_last,stock_size-after_last)) if extent[2]]


def write(item,original,target,output,check):
    size,pin=STOCK[item['name']]
    if item['original']!={'size':size,'sha256':pin}:
        raise PatchError('source_changed')
    output_size=item['output']['size']
    validators={ASSET:archive_spans,SIDECAR:sidecar_spans,STORY:compiled_spans}
    try:
        copies=validators[item['name']](original,target,size,output_size,check)
    except (ValueError,FormatError,GameAssetError) as error:
        raise PatchError('invalid_outputs') from error
    result=encode(original,target,output,size,output_size,copies,checkpoint=check)
    if result['original_sha256']!=pin or result['output_sha256']!=item['output']['sha256'] or result['literal_bytes']:
        raise PatchError('invalid_outputs')
    return result
