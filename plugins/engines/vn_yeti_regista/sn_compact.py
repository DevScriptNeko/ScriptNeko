# SPDX-License-Identifier: GPL-3.0-only
"""Retain eligible stock LZSS flag groups when localized SN scenes grow."""
from struct import pack

from . import sn_text


WINDOW=sn_text.lzss.WINDOW
MASK=WINDOW-1
INIT=sn_text.lzss.INITIAL_POSITION


def padded_scene(original,fields,translations):
    revised=sn_text.patch_scene(original,fields,translations)
    growth=len(revised)-len(original)
    if growth:
        revised+=bytes((-growth)%WINDOW)
        sn_text.require(len(revised)<=sn_text.MAX_MEMBER,'Edited scene exceeds native limit')
    return revised


def groups(stock,size):
    source,position=4,0
    while position<size:
        a,start=source,position
        flags=stock[source]
        source+=1
        for bit in range(8):
            if flags & (1<<bit):
                source+=1
                position+=1
            else:
                position+=(stock[source+1]&15)+3
                source+=2
            if position==size:
                break
        sn_text.require(position<=size,'LZSS group crosses stock boundary')
        yield a,source,start,position
    sn_text.require(source==len(stock),'Unexpected stock compressed suffix')


def prefix_spans(original,revised):
    # The native directory stays at the same offset. Each untouched part of
    # a member is still positioned at the same ring-window phase.
    first=offset=after=sn_text.PIECES*16
    matches=[]
    for old,new in zip(original,revised,strict=True):
        growth=len(new)-len(old)
        sn_text.require(growth>=0 and growth%WINDOW==0,'Localized SN size changed the LZSS ring phase')
        offset+=len(old)
        after+=len(old)
        if growth:
            matches.append((first,offset,after-offset))
            first=offset
            after+=growth
    if first<offset:
        matches.append((first,offset,after-offset))
    return matches


def copy_groups(stock,old,new,spans):
    index=0
    runs=[]
    for packed_start,packed_stop,start,stop in groups(stock,len(old)):
        while index<len(spans) and start>=spans[index][1]:
            index+=1
        if index==len(spans):
            break
        first,last,shift=spans[index]
        # Never borrow a terminal partial flag group at the end of stock.
        # Its unused bits could be interpreted as tokens after growth.
        if (stop==len(old) or not first<=start<stop<=last
                or (shift and start-WINDOW<first)):
            continue
        if old[max(0,start-WINDOW):stop]!=new[max(0,start-WINDOW+shift):stop+shift]:
            continue
        a,b=start+shift,stop+shift
        if runs and runs[-1][1]==packed_start and runs[-1][3]==a:
            first_pack,_,first_output,_=runs[-1]
            runs[-1]=(first_pack,packed_stop,first_output,b)
        else:
            runs.append((packed_start,packed_stop,a,b))
    return runs


def literals(output,raw):
    for start in range(0,len(raw),8):
        chunk=raw[start:start+8]
        output.append((1<<len(chunk))-1)
        output.extend(chunk)


def dirty(output,data,start,end,align):
    length=end-start
    remainder=length%8
    if not align or remainder==0:
        literals(output,data[start:end])
        return True
    # Replacing 3–10 literals with one exact stock-window backreference
    # adjusts the token count to a flag-byte boundary.
    width=10 if remainder==1 else remainder+1
    lookahead=max(start,min(end-width+1,start+16*1024))
    for pos in range(start,lookahead):
        history=data.find(data[pos:pos+width],max(0,pos-WINDOW),pos)
        if history<0:
            continue
        flags_at=None
        bit=0
        pos_out=start
        while pos_out<end:
            if bit==0:
                flags_at=len(output)
                output.append(0)
            if pos_out==pos:
                ref=(INIT+history)&MASK
                output.extend((ref&255,((ref>>8)<<4)|(width-3)))
                pos_out+=width
            else:
                output[flags_at]|=1<<bit
                output.append(data[pos_out])
                pos_out+=1
            bit=(bit+1)%8
        sn_text.require(bit==0,'Modified chunk ends inside a flag byte')
        return True
    return False


def pack_preserving(stock,before,after):
    old=sn_text.pack_scenes(before)
    new=sn_text.pack_scenes(after)
    sn_text.require(sn_text.lzss.unpack(stock)==old,'Stock LZSS changed before compact encoding')
    runs=copy_groups(stock,old,new,prefix_spans(before,after))
    output=bytearray(pack('<I',len(new)))
    position=0
    kept=[]
    for compressed_first,compressed_last,first,last in runs:
        if compressed_last-compressed_first<64:
            continue
        if not dirty(output,new,position,first,True):
            continue
        kept.append((compressed_first,len(output),compressed_last-compressed_first))
        output.extend(stock[compressed_first:compressed_last])
        position=last
    dirty(output,new,position,len(new),False)
    result=bytes(output)
    sn_text.require(sn_text.lzss.unpack(result)==new,'Compact native LZSS re-encoding did not re-open')
    return result,kept
