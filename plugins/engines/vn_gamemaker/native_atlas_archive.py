# SPDX-License-Identifier: GPL-3.0-only
"""Exact VA-11 Hall-A GameMaker 1 texture pages without interpreting scripts."""
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from struct import Struct, error as StructError
from zlib import crc32

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Cancellation, GameAssetError

FORMAT = 'vn_gamemaker:va11-native-png-pages'
CONFIG = {'variant':'va11-win-2446240-raster-pages-v1'}
FORM = Struct('<4sI')
WORD = Struct('<I')
ITEM = Struct('<11H')
PNG_CHUNK = Struct('>I4s')
PNG = bytes.fromhex('89504e470d0a1a0a')
MAX_SOURCE = 256 * 1024**2
MAX_IMAGE = 32 * 1024**2
TAGS = (b'IHDR',b'sRGB',b'gAMA',b'pHYs',b'IDAT',b'IEND')


@dataclass(frozen=True)
class Snapshot:
    texture_start: int
    audio_start: int
    audio_addresses: tuple
    descriptors: tuple
    payloads: tuple
    holder_sha256: bytes


def require(condition, message):
    if not condition:
        raise GameAssetError('variant',message)


def extent(stream):
    stream.seek(0,2)
    return stream.tell()


def at(stream, position, size):
    stream.seek(position)
    remaining=size
    parts=[]
    while remaining:
        count=min(remaining,1024*1024)
        raw=stream.read(count)
        require(type(raw) is bytes and len(raw)==count, 'Truncated VA11 archive data.')
        parts.append(raw)
        remaining-=count
    return b''.join(parts)


def put(stream,data):
    for start in range(0,len(data),1024*1024):
        portion=data[start:start+1024*1024]
        require(stream.write(portion)==len(portion),'Could not write complete VA11 archive data.')


def offsets(raw, position, count):
    require(WORD.unpack_from(raw,position)[0]==count, 'Unexpected VA11 table size.')
    begin = position + 4
    values = tuple(value for value, in WORD.iter_unpack(raw[begin:begin + 4*count]))
    require(len(values)==count and tuple(sorted(set(values)))==values, 'Invalid VA11 offsets.')
    return values


def png_framing(raw):
    require(raw.startswith(PNG), 'Expected a clear VA11 PNG page.')
    cursor, tags, nonpixel = len(PNG), [], []
    while cursor < len(raw):
        require(cursor+12<=len(raw), 'Truncated VA11 PNG chunk.')
        length,tag = PNG_CHUNK.unpack_from(raw,cursor)
        checksum = cursor+8+length
        end = checksum+4
        require(end<=len(raw) and crc32(raw[cursor+4:checksum])==int.from_bytes(raw[checksum:end],'big'),
                'Invalid VA11 PNG checksum or extent.')
        tags.append(tag)
        if tag!=b'IDAT':
            nonpixel.append(raw[cursor:end])
        cursor=end
        if tag==b'IEND':
            break
    require(bool(tags) and tuple(dict.fromkeys(tags))==TAGS and tags[-1]==b'IEND',
            'Unexpected VA11 PNG metadata or pixels.')
    require(raw[24:29]==bytes((8,6,0,0,0)), 'Expected RGBA8 VA11 texture pages.')
    return cursor,tuple(nonpixel)


def same_stream(first, second):
    if first is second:
        return True
    try:
        return first.fileno()==second.fileno()
    except (AttributeError,OSError,TypeError):
        return False


class Va11TexturePages:
    api_version=1
    batch_read_api_version=1
    codec_id=FORMAT
    version='1.0.0'
    can_write=True

    def __init__(self,cancellation=None):
        self.cancellation=cancellation or Cancellation()

    @staticmethod
    def validate_config(config):
        require(isinstance(config,Mapping) and dict(config)==CONFIG,'Select the qualified VA11 texture archive.')

    def inspect(self, source, config):
        self.validate_config(config)
        size=extent(source)
        require(0<size<=MAX_SOURCE,'VA11 archive exceeds supported size.')
        require(FORM.unpack(at(source,0,8))==(b'FORM',size-8),'Invalid VA11 top-level container.')
        chunks, cursor = {}, 8
        while cursor<size:
            self.cancellation.check()
            name,length=FORM.unpack(at(source,cursor,8))
            start=cursor+8
            cursor=start+length
            require(name not in chunks and cursor<=size, 'Unknown or duplicate VA11 chunk.')
            chunks[name]=(start,cursor)
        require(cursor==size and list(chunks)[-2:]==[b'TXTR',b'AUDO'] and b'TPAG' in chunks,
                'Expected terminal VA11 texture and audio chunks.')
        texture_start,texture_end=chunks[b'TXTR']
        audio_start,_=chunks[b'AUDO']
        try:
            prefix=at(source,0,texture_start)
            texture_data=at(source,texture_start,texture_end-texture_start)
            table=offsets(texture_data,0,46)
            require(table[0]==texture_start+188 and all(right==left+8 for left,right in zip(table,table[1:])),
                    'Unexpected VA11 texture descriptor array.')
            starts=[]
            for record in table:
                descriptor, payload=Struct('<II').unpack_from(texture_data,record-texture_start)
                require(not descriptor and not payload%128, 'Invalid VA11 embedded texture descriptor.')
                starts.append(payload)
            require(tuple(starts)==tuple(sorted(set(starts))) and table[-1]+8<=starts[0]<starts[-1]<texture_end,
                    'Unexpected VA11 image addresses.')
            require(not any(texture_data[table[-1]+8-texture_start:starts[0]-texture_start]),
                    'Nonzero padding before VA11 image data.')
            payloads, shapes=[],[]
            for start, next_start in zip(starts,(*starts[1:],texture_end),strict=True):
                raw=texture_data[start-texture_start:next_start-texture_start]
                count,metadata=png_framing(raw)
                require(count<=MAX_IMAGE and next_start-start-count<128 and not any(raw[count:]),
                        'Unsupported texture page padding or extent.')
                payloads.append((start,count,sha256(raw[:count]).digest(),metadata))
                shapes.append((int.from_bytes(raw[16:20],'big'),int.from_bytes(raw[20:24],'big')))
            tpag_start,tpag_stop=chunks[b'TPAG']
            regions=offsets(prefix,tpag_start,2390)
            require(regions[0]==tpag_start+4*(2390+1) and regions[-1]+ITEM.size<=tpag_stop,
                    'Unexpected VA11 texture crop directory.')
            for record in regions:
                x,y,width,height,*_,page=ITEM.unpack_from(prefix,record)
                require(page<len(shapes) and width>0 and height>0
                        and x+width<=shapes[page][0] and y+height<=shapes[page][1],
                        'VA11 sprite region crosses its source canvas.')
            audio_index=at(source,audio_start,4*(120+1))
            audio=offsets(audio_index,0,120)
            require(audio[0]==audio_start+len(audio_index) and audio[-1]+4<size,
                    'VA11 audio table is outside the native source.')
            pins=set(audio)
            require(not any(value in pins for value, in WORD.iter_unpack(prefix)),
                    'An earlier VA11 chunk uses an absolute audio reference.')
        except StructError as exc:
            raise GameAssetError('variant','Invalid VA11 container layout.') from exc
        identity=sha256(prefix+audio_index).digest()
        members=tuple(ArchiveMember(f'page-{i:02d}',f'textures/page-{i:02d}.png',item[1])
                      for i,item in enumerate(payloads))
        return ArchiveIndex(FORMAT,members,Snapshot(texture_start,audio_start,audio,table,tuple(payloads),identity))

    def checked(self,source,index,config):
        fresh=self.inspect(source,config)
        require(type(index) is ArchiveIndex and index==fresh and index.state==fresh.state,
                'VA11 archive changed after inspection.')
        return fresh

    def read_members(self,source,index,keys,open_output,config):
        fresh=self.checked(source,index,config)
        require(type(keys) is tuple and len(keys)<=len(fresh.members) and len(set(keys))==len(keys),
                'Expected exact distinct VA11 texture pages.')
        descriptors=dict(zip((member.key for member in fresh.members),fresh.state.payloads,strict=True))
        for key in keys:
            self.cancellation.check()
            fresh.member(key)
            payload,size,digest,_=descriptors[key]
            raw=at(source,payload,size)
            require(sha256(raw).digest()==digest,'VA11 texture page changed during export.')
            with open_output(key) as output:
                put(output,raw)

    def read_member(self,source,index,key,output,config):
        @contextmanager
        def single(_):
            yield output
        self.read_members(source,index,(key,),single,config)

    def transfer(self,source,source_at,count,output):
        while count:
            self.cancellation.check()
            chunk=at(source,source_at,min(count,1024*1024))
            require(output.write(chunk)==len(chunk),'Could not write complete VA11 archive.')
            source_at+=len(chunk)
            count-=len(chunk)

    def rebuild(self,source,index,replacements,output,config):
        fresh=self.checked(source,index,config)
        require(isinstance(replacements,Mapping) and len(replacements)<=len(fresh.members)
                and not same_stream(source,output),'Invalid VA11 replacement contract.')
        sources={}
        for key,stream in replacements.items():
            fresh.member(key)
            require(not same_stream(stream,source) and not same_stream(stream,output),'VA11 streams must be distinct.')
            length=extent(stream)
            require(0<length<=MAX_IMAGE,'VA11 replacement exceeds the page size budget.')
            sources[key]=at(stream,0,length)
        output.seek(0)
        if not sources:
            self.transfer(source,0,extent(source),output)
            output.truncate()
            return
        state=fresh.state
        initial=state.payloads[0][0]
        head=bytearray(at(source,0,initial))
        pages=[]
        end=initial
        for member,slot,descriptor in zip(fresh.members,state.payloads,state.descriptors,strict=True):
            self.cancellation.check()
            start,count,digest,metadata=slot
            original=at(source,start,count)
            require(sha256(original).digest()==digest,'VA11 page changed before native rebuild.')
            page=sources.get(member.key,original)
            serialized_page,current_metadata=png_framing(page)
            require(serialized_page==len(page) and metadata==current_metadata,
                    'Native VA11 PNG metadata and canvas must remain unchanged.')
            WORD.pack_into(head,descriptor+4,end)
            end+=len(page)
            alignment=4 if member==fresh.members[-1] else 128
            padding=-end%alignment
            pages.append((page,padding))
            end+=padding
        audio_begin=end+8
        shift=audio_begin-state.audio_start
        output_length=extent(source)+shift
        require(output_length<=MAX_SOURCE,'VA11 rebuild exceeds supported size.')
        FORM.pack_into(head,0,b'FORM',output_length-8)
        FORM.pack_into(head,state.texture_start-8,b'TXTR',end-state.texture_start)
        put(output,head)
        for page,padding in pages:
            put(output,page)
            put(output,bytes(padding))
        intro=bytearray(at(source,state.audio_start-8,8+4*(1+len(state.audio_addresses))))
        for ordinal,old in enumerate(state.audio_addresses,1):
            WORD.pack_into(intro,8+4*ordinal,old+shift)
        put(output,intro)
        audio_data=state.audio_addresses[0]
        self.transfer(source,audio_data,extent(source)-audio_data,output)
        output.truncate()
        require(extent(output)==output_length,'VA11 archive output extent changed unexpectedly.')
