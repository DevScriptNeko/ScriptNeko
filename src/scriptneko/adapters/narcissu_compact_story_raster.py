# SPDX-License-Identifier: GPL-3.0-only
"""Guarded fixed-extent plain EN text and one NBZ BMP for the compact Narcissu trial."""
from bz2 import compress
from hashlib import sha256
from io import BytesIO
from struct import pack, pack_into, unpack_from

from PIL import Image

from plugins.vn_narcissu_native.authored_voices import AuthoredQuoteVoiceRoles
from plugins.vn_ponscripter.nbz_archive import NBZ_VARIANT, NSANBZArchiveCodec
from scriptneko.sdk import decode_png_rgba
from scriptneko.game_patches.delta_shifted_xor import encode


SCRIPT='0.utf'
ARC='arc1.nsa'
MEMBER='english/1/cat09.bmp'
KEY='member-000087'
CFG={'variant':NBZ_VARIANT}
PINS={
    SCRIPT:('7e12c74957075820757fc5f1d33ad8f9d99da11762c408c13a10f33d63f48865',2_399_387),
    ARC:('00ea5067e04f6b5870058e973dd8aeefd9de4af204e15c25d5b756986c623ea4',16_998_308),
}


def require(value,message):
    if not value:
        raise ValueError(message)


def verify_stock(name,raw):
    pin,size=PINS[name]
    require(len(raw)==size and sha256(raw).hexdigest()==pin,'Wrong installed Narcissu baseline')


def copies_for(size,changed):
    rows=[]
    position=0
    for first,last in changed:
        require(position<=first<=last<=size,'Overlapping fixed-extent edits')
        if position<first:
            rows.append((position,position,first-position))
        position=last
    if position<size:
        rows.append((position,position,size-position))
    return rows


def fixed_script(stock,output,config):
    verify_stock(SCRIPT,stock)
    require(len(stock)==len(output) and stock!=output,'Use one same-width native EN dialogue replacement')
    first=next(i for i,(a,b) in enumerate(zip(stock,output,strict=True)) if a!=b)
    last=len(stock)-next(i for i,(a,b) in enumerate(zip(reversed(stock),reversed(output),strict=True)) if a!=b)
    require(last-first<=4096 and not any(c in stock[first:last] or c in output[first:last] for c in (b'\r',b'\n',b'\0')),
            'The compact text scope covers one bounded source line')
    codec=AuthoredQuoteVoiceRoles()
    before=codec.parse(stock,config)
    after=codec.parse(output,config)
    require(len(before.units)==len(after.units),'The native EN text layout changed')
    revised=[]
    for old,new in zip(before.units,after.units,strict=True):
        require((old.key,old.speaker)==(new.key,new.speaker),'The source-authored speaker or unit keys changed')
        if old.source!=new.source:
            revised.append((old,new))
    require(len(revised)==1 and revised[0][0].speaker is not None,
            'The fixed-width compact path accepts one authored dialogue edit')
    old,new=revised[0]
    require(codec.render(before,{old.key:new.source},config)==output,
            'The compact output differs from the canonical native writer')
    return output,copies_for(len(stock),[(first,last)])


def bmp_overlay(stock,png):
    require(stock[:2]==b'BM' and len(stock)==1_440_056,'Expected the installed 24-bit BMP')
    offset,=unpack_from('<I',stock,10)
    dib,w,h,planes,depth,mode=unpack_from('<IiiHHI',stock,14)
    require((offset,dib,w,h,planes,depth,mode)==(54,40,800,600,1,24,0),
            'The archived BMP header differs from its fixed RGB layout')
    width,height,rgba=decode_png_rgba(png)
    require((width,height)==(w,h) and all(alpha==255 for alpha in rgba[3::4]),
            'Prepared PNG changes dimensions or unsupported opacity')
    rgb=Image.frombytes('RGBA',(w,h),rgba).convert('RGB').tobytes('raw','BGR')
    result=bytearray(stock)
    row=w*3
    for y in range(h):
        base=offset+(h-1-y)*row
        result[base:base+row]=rgb[y*row:(y+1)*row]
    require(result!=stock,'Prepared PNG leaves the stock BMP unchanged')
    return result


def member_bytes(codec,stream,index,member):
    output=BytesIO()
    codec.read_member(stream,index,member.key,output,CFG)
    return output.getvalue()


def fixed_archive(stock,output):
    verify_stock(ARC,stock)
    require(len(stock)<len(output)<=len(stock)+2*1024**2,'Compact BMP expects one bounded append-native export')
    codec=NSANBZArchiveCodec()
    current=BytesIO(stock)
    proposed=BytesIO(output)
    old,new=codec.inspect(current,CFG),codec.inspect(proposed,CFG)
    initial,append=old.member(KEY),new.member(KEY)
    prior,next_=initial.state,append.state
    require(initial.name==append.name==MEMBER and prior.method==next_.method==4
            and next_.offset==len(stock) and next_.offset+next_.stored==len(output)
            and len(old.members)==len(new.members)==269 and old.state.base==new.state.base,
            'Unexpected compact NBZ bitmap record')
    at=prior.fields_at
    require(stock[:at]==output[:at] and stock[at+12:]==output[at+12:len(stock)]
            and all(a==b for a,b in zip(old.members,new.members,strict=True) if a.key!=KEY),
            'The native append export changed other archive records')
    native=member_bytes(codec,current,old,initial)
    wanted=member_bytes(codec,proposed,new,append)
    require(wanted.startswith(b'\x89PNG\r\n\x1a\n'),'Expected the existing native PNG promotion')
    bmp=bmp_overlay(native,wanted)
    for level in (9,6,3,1):
        data=pack('>I',len(bmp))+compress(bmp,level)
        if len(data)<=prior.stored:
            break
    else:
        raise ValueError('Edited NBZ BMP does not fit its exact stock extent')
    compact=bytearray(stock)
    pack_into('>I',compact,at+4,len(data))
    compact[prior.offset:prior.offset+len(data)]=data
    rebuilt=BytesIO(compact)
    checked=codec.inspect(rebuilt,CFG)
    member=checked.member(KEY)
    require(member.state.offset==prior.offset and member.state.original==prior.original
            and all(a==b for a,b in zip(old.members,checked.members,strict=True) if a.key!=KEY)
            and member_bytes(codec,rebuilt,checked,member)==bmp,
            'Fresh native NBZ read disagrees with the fixed bitmap')
    with Image.open(BytesIO(bmp)) as image:
        require(image.convert('RGBA').tobytes()==decode_png_rgba(wanted)[2],
                'Fixed BMP rendering differs from the approved PNG')
    return compact,copies_for(len(stock),[(at+4,at+8),(prior.offset,prior.offset+len(data))])


def write(name,original,target,output,copies,check):
    stock,size=PINS[name]
    info=encode(original,target,output,size,size,copies,checkpoint=check)
    require(info['original_sha256']==stock and info['literal_bytes']==0,'The fixed transport does not match stock')
    return info
