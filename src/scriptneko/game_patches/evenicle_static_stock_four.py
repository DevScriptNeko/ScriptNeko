# SPDX-License-Identifier: GPL-3.0-only
"""Scope stock-relative transport to four verified inherited Evenicle 1.6 carriers."""
from hashlib import sha256
from struct import pack, pack_into
import zlib

from scriptneko.game_patches import delta, midblock_shrink, midblock_window, short_resize_stock_delta, short_stock_delta
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.norco_full_stock_delta import balanced, widths
from scriptneko.game_patches.reader import require
from scriptneko.sdk import FormatError, GameAssetError, decode_png_rgba

from plugins.vn_alicesoft_system4.afa2 import CONFIG as AFA, HEADER, Afa2Archive, read, size
from plugins.vn_alicesoft_system4.ain6 import Ain6Messages, LIMIT as AIN_LIMIT
from plugins.vn_alicesoft_system4.evenicle_battle_actors_union import AIN_CONFIG, equivalent_text
from plugins.vn_alicesoft_system4.evenicle_extf_alias_union import CONFIG as EX_FORMAT, EvenicleSynchronizedBattleSpeech
from plugins.vn_alicesoft_system4.evenicle_extf_battle import LIMIT as EX_LIMIT
from plugins.vn_alicesoft_system4.evenicle_pact_ui import CONFIG as PACT, EveniclePactUI
from plugins.vn_alicesoft_system4.webp import CONFIG as WEBP, System4Webp


PROFILE='profile_evenicle_localization:windows-steam-955560-ai2-afa2-extf-map-raster-v1','1.6.0'
AIN,EX,CG,UI='Evenicle.ain','Evenicle.ex','EvenicleCG.afa','EveniclePact.afa'
STOCKS={
    AIN: (3939214,'ee168f95d7acf0ccf61fe3208ca54b5e50741f0881ab40db0b67e1ebe55812a6'),
    EX: (68265,'208a9cef095e7b89e70ae6d3ef8e752244315fa11a156776a883dfc9ab5d9271'),
    CG: (220357812,'eb2753f3f1f26265070f610248b6b37ec2a46ca765452a9f21c638b38adb260a'),
    UI: (41044,'cc3d39b06322ab17479c9631e967bbe7896e2244b71d8955ec5bc3023f96ee90'),
}
MAX_ART_BYTES=32*1024**2
MAX_UI_BYTES=512*1024
SHORT_CODECS={
    codec.ALGORITHM:codec for codec in (midblock_shrink,midblock_window,short_resize_stock_delta,short_stock_delta)
}


def applies(profile,item):
    name=item.get('name')
    return (profile.get('profile_id'),profile.get('version'))==PROFILE and name==item.get('path') and name in STOCKS


def algorithm(profile,name,path,original,output):
    require(applies(profile,dict(name=name,path=path)),'invalid_outputs')
    stock,stock_sha=STOCKS[name]
    target=output['size']
    require(original==dict(size=stock,sha256=stock_sha),'source_changed')
    if original==output:
        return delta.ALGORITHM
    if 0<stock==target<delta.BLOCK:
        return short_stock_delta.ALGORITHM
    if short_resize_stock_delta.valid_sizes(stock,target):
        return short_resize_stock_delta.ALGORITHM
    if midblock_shrink.valid_sizes(stock,target):
        return midblock_shrink.ALGORITHM
    if midblock_window.valid_sizes(stock,target):
        return midblock_window.ALGORITHM
    require(stock>=delta.BLOCK and target>=delta.BLOCK,'invalid_outputs')
    if name==EX:
        widths(stock,target)
    return delta.ALGORITHM


def required_dialects(profile,plan,outputs):
    return {algorithm(profile,row['name'],row['path'],{k:row[k] for k in ('size','sha256')},
        {k:outputs[row['name']][k] for k in ('size','sha256')}) for row in plan['files']
        if applies(profile,row)}


def shared_prefix(before,after):
    end=0
    for a,b in zip(before,after):
        if a!=b:
            break
        end+=1
    return end


def shared_suffix(before,after,prefix):
    end=0
    for a,b in zip(reversed(before[prefix:]),reversed(after[prefix:])):
        if a!=b:
            break
        end+=1
    return end


def text_spans(name,stock,target):
    codec,cfg,limit=(Ain6Messages(),AIN_CONFIG,AIN_LIMIT) if name==AIN else (
        EvenicleSynchronizedBattleSpeech(),EX_FORMAT,EX_LIMIT+32)
    require(0<size(stock)<=limit and 0<size(target)<=limit,'output_changed')
    old,new=read(stock,0,size(stock)),read(target,0,size(target))
    equivalent_text(codec,old,new,cfg)
    prefix=shared_prefix(old,new)
    suffix=shared_suffix(old,new,prefix)
    require(prefix>=4 and old!=new,'output_changed')
    copies=[(0,0,prefix)]
    if suffix:
        copies.append((len(old)-suffix,len(new)-suffix,suffix))
    return copies


def canonical_art(old,new):
    codec=System4Webp()
    source=codec.decode(old,WEBP)
    target=codec.decode(new,WEBP)
    before,=source.frames
    after,=target.frames
    same_size=decode_png_rgba(before.png)[:2]==decode_png_rgba(after.png)[:2]
    require(same_size and before.frame_id==after.frame_id
        and codec.encode(source,{before.frame_id:after.png},WEBP)==new,'output_changed')


def member_edit(name,old,new,stock,target):
    amount=MAX_ART_BYTES if name==CG else MAX_UI_BYTES
    require(0<old.size<=amount and 0<new.size<=amount,'output_changed')
    original=read(stock,old.state.offset,old.size)
    candidate=read(target,new.state.offset,new.size)
    require(original!=candidate,'output_changed')
    if name==CG:
        require(old.name.casefold().endswith('.webp'),'output_changed')
        canonical_art(original,candidate)
    else:
        require(old.name.casefold().endswith('.pact'),'output_changed')
        equivalent_text(EveniclePactUI(),original,candidate,PACT)


def archive_spans(name,stock,target,checkpoint):
    archive=Afa2Archive()
    before=archive.inspect(stock,AFA)
    after=archive.inspect(target,AFA)
    data_offset=before.state.data_offset
    require(len(before.members)==len(after.members) and after.state.data_offset==data_offset,'output_changed')
    expected=bytearray(before.state.table)
    changed=[]
    for old,new in zip(before.members,after.members,strict=True):
        checkpoint()
        require((old.key,old.name,old.state.table_pointer)==(new.key,new.name,new.state.table_pointer),'output_changed')
        if (old.state.offset,old.size)==(new.state.offset,new.size):
            continue
        changed.append((old,new))
    cursor=before.state.length
    for old,new in sorted(changed,key=lambda pair:pair[1].state.offset):
        checkpoint()
        require(new.state.offset==cursor,'output_changed')
        member_edit(name,old,new,stock,target)
        pack_into('<II',expected,old.state.table_pointer,cursor-data_offset,new.size)
        cursor+=new.size
    require(bool(changed) and cursor==after.state.length and expected==after.state.table,'output_changed')
    compressed=zlib.compress(expected,9)
    padding=data_offset-HEADER.size-len(compressed)
    require(padding>=8,'output_changed')
    header=bytearray(read(stock,0,HEADER.size))
    pack_into('<I',header,32,len(compressed)+16)
    metadata=bytes(header)+compressed+b'DUMM'+pack('<I',padding)+bytes(padding-8)+b'DATA'+pack('<I',cursor-data_offset)
    start=data_offset+8
    require(read(target,0,start)==metadata,'output_changed')
    # The source body is a single preserved region. The block encoder
    # verifies every corresponding source byte, including each member's
    # former payload and any intervening unknown stock bytes.
    return [(start,start,before.state.length-start)]


def write(profile,item,original,target,destination,checkpoint=None):
    check=checkpoint or (lambda:None)
    require(applies(profile,item),'invalid_outputs')
    name=item['name']
    length,pin=STOCKS[name]
    kind=algorithm(profile,name,item['path'],item['original'],item['output'])
    require(item['original']=={'size':length,'sha256':pin} and size(original)==length,'source_changed')
    revised_length=item['output']['size']
    require(size(target)==revised_length,'output_changed')
    require(item['payload']['algorithm']==kind,'invalid_outputs')
    try:
        copies=(text_spans(name,original,target) if name in (AIN,EX)
            else archive_spans(name,original,target,check))
    except (FormatError,GameAssetError) as error:
        raise PatchError('output_changed') from error
    if kind in SHORT_CODECS:
        for old_at,new_at,count in copies:
            require(read(original,old_at,count)==read(target,new_at,count),'output_changed')
        stock,revised=read(original,0,length),read(target,0,revised_length)
        stock_hash,revised_hash=sha256(stock).hexdigest(),sha256(revised).hexdigest()
        require(stock_hash==pin,'source_changed')
        require(revised_hash==item['output']['sha256'],'output_changed')
        wire=SHORT_CODECS[kind].encode(stock,revised)
        require(destination.write(wire)==len(wire),'invalid_outputs')
        return dict(original_sha256=stock_hash,output_sha256=revised_hash,
            stock_copy_bytes=0,stock_xor_bytes=revised_length,literal_bytes=0)
    last_window=revised_length if revised_length<2*delta.BLOCK else delta.BLOCK+revised_length%delta.BLOCK
    if name==EX and last_window>length:
        for old_at,new_at,count in copies:
            require(read(original,old_at,count)==read(target,new_at,count),'output_changed')
        proof=balanced(original,target,destination,length,revised_length,check)
    else:
        proof=encode(original,target,destination,length,revised_length,copies,check)
    require(proof['original_sha256']==pin,'source_changed')
    require(proof['output_sha256']==item['output']['sha256'] and proof['literal_bytes']==0,'output_changed')
    return proof
