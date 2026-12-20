# SPDX-License-Identifier: GPL-3.0-only
"""Stock-dependent v2 delivery for 18 proved Danganronpa 2 VP8 ranges."""

from dataclasses import dataclass
from gzip import GzipFile
from hashlib import sha256
import json
from pathlib import Path
from struct import pack,pack_into

from .delta import BLOCK, CHUNK, MAGIC, _check, _xor
from .errors import PatchError


PROFILE = ('profile_danganronpa2_en:windows-1312489-en-verified-lin-graphics','1.5.0')
ARCHIVE = 'dr2_data.wad'
CATALOG_SHA = '4174c4f1e886d367d83b2bfa08e3b3a50eec36c8757cac5e6a0ba0929ec064dd'
FRAME_LIMIT = 2*1024**2
DONOR_LIMIT = 32*1024**2
TOTAL_DONORS = 192*1024**2
NATIVE_LIMIT = 8*1024**2


@dataclass(frozen=True)
class CommonAsset:
    member: str
    key: str
    size: int
    offset: int
    field: int
    sha256: str


ICNS = CommonAsset('Dr2/data/all/icon/DR2.icns','member-001705',322360,1393510851,94463,
                  '991f8db2f94c0384345fe95dcda2cb8f7e9cc2efacc5be83aef9ff1156e42337')
UI = CommonAsset('dr_localization.bin','member-023870',15558,3147774081,1507615,
                '9594bbe45bc2896c263e6bc7a8efa7e3267668496099fb14b539800292f579cd')
COMMON_ASSETS = (ICNS,UI)


def require(condition,code):
    if not condition:
        raise PatchError(code)


def catalogue():
    data = Path(__file__).with_name('dr2_movie_catalog.json').read_bytes()
    require(sha256(data).hexdigest()==CATALOG_SHA,'source_changed')
    result = json.loads(data)
    require(result['schema']==1 and result['app_id']==413420 and len(result['movies'])==18,'source_changed')
    return result


@dataclass(frozen=True)
class MovieSlice:
    name: str
    size: int
    sha256: str


@dataclass(frozen=True)
class NativeSlice:
    asset: CommonAsset
    size: int
    sha256: str


@dataclass(frozen=True)
class Content:
    natives: tuple
    movies: tuple


def applies(profile,name,path):
    return (profile['profile_id'],profile['version'])==PROFILE and name==path==ARCHIVE


def segments(length):
    require(length==0 or length>=BLOCK,'invalid_outputs')
    bulk = length-length%BLOCK
    if bulk!=length:
        bulk -= BLOCK
    for offset in range(0,bulk,BLOCK):
        yield offset,BLOCK
    if bulk!=length:
        yield bulk,length-bulk


def append_operations(movie,donor_size):
    """Cover short stock spans with adjacent stock-bound residuals, not literals."""
    lead,old_end = movie['clip_byte_interval']
    origin = movie['offset']
    suffix = movie['extent']-old_end
    end = lead+donor_size+suffix
    new_after = lead+donor_size
    start_body,end_body = 0,end
    if lead<BLOCK:
        mapping = max(origin,origin+old_end-new_after) if new_after<BLOCK else origin
        yield b'X',mapping,0,BLOCK
        start_body = BLOCK
    if 0<suffix<BLOCK:
        end_body -= BLOCK
    require(start_body<=end_body,'invalid_outputs')
    ranges = ((0,lead,origin),(lead,new_after,None),(new_after,end,origin+old_end))
    for first,last,source in ranges:
        start = max(first,start_body)
        stop = min(last,end_body)
        if stop<=start:
            continue
        if source is None:
            for at in range(start,stop,CHUNK):
                yield b'A',None,at,min(CHUNK,stop-at)
        else:
            for offset,count in segments(stop-start):
                yield b'C' if count==BLOCK else b'X',source+start-first+offset,start+offset,count
    if end_body<end:
        yield b'X',origin+movie['extent']-BLOCK,end_body,BLOCK


def read(stream,length,code):
    data = stream.read(length)
    require(len(data)==length,code)
    return data


def encode(original,target,destination,original_size,output_size,content,checkpoint,progress):
    data = catalogue()
    movies = data['movies']
    require(type(content) is Content and type(content.natives) is tuple and len(content.natives) in (0,len(COMMON_ASSETS)),
            'invalid_outputs')
    spans = content.movies
    if content.natives:
        require(all(type(item) is NativeSlice and item.asset==asset and type(item.size) is int and 1<=item.size<=NATIVE_LIMIT
                    for asset,item in zip(COMMON_ASSETS,content.natives,strict=True)), 'invalid_outputs')
    require(type(spans) is tuple and 1<=len(spans)<=len(movies) and all(
        type(item) is MovieSlice and type(item.size) is int and 1<=item.size<=DONOR_LIMIT and item.name in movies for item in spans),
        'invalid_outputs')
    require(len({row.name for row in spans})==len(spans) and sum(row.size for row in spans)<=TOTAL_DONORS
            and original_size==data['stock_size'],'invalid_outputs')
    required_order = sorted(spans,key=lambda row:movies[row.name]['offset'])
    require(list(spans)==required_order,'invalid_outputs')
    edited_extents,index_fields = {},{}
    cursor = original_size
    for part in content.natives:
        asset = part.asset
        index_fields[asset.field] = (asset.size,asset.offset-data['metadata_size'],part.size,cursor-data['metadata_size'])
        cursor += part.size
    for span in spans:
        movie = movies[span.name]
        first,last = movie['clip_byte_interval']
        extent = first+span.size+movie['extent']-last
        edited_extents[span.name] = extent
        index_fields[movie['field_offset']] = (movie['extent'],movie['offset']-data['metadata_size'],
                                               extent,cursor-data['metadata_size'])
        cursor += extent
    require(cursor==output_size,'invalid_outputs')
    baseline,revised = sha256(),sha256()
    received = 0

    def advance(count):
        nonlocal received
        received += count
        if progress:
            progress(received)

    with GzipFile(fileobj=destination,mode='wb',compresslevel=6,mtime=0,filename='') as wire:
        wire.write(MAGIC+pack('<QQ',original_size,output_size))
        for offset,count in segments(original_size):
            _check(checkpoint)
            source = read(original,count,'source_changed')
            after = read(target,count,'output_changed')
            baseline.update(source)
            revised.update(after)
            old = bytearray(source)
            for field,(old_size,old_offset,new_size,new_offset) in index_fields.items():
                if offset<=field<offset+count:
                    relative = field-offset
                    require(relative+16<=count and old[relative:relative+16]==pack('<QQ',old_size,old_offset),
                            'source_changed')
                    pack_into('<QQ',old,relative,new_size,new_offset)
            require(old==after,'output_changed')
            if source==after and count==BLOCK:
                wire.write(b'C'+pack('<QI',offset,count))
            else:
                wire.write(b'X'+pack('<QI',offset,count)+_xor(source,after))
            advance(count)
        require(not original.read(1) and baseline.hexdigest()==data['stock_sha256'],'source_changed')

        # Both alternate native assets were reconstructed by the same codecs
        # that exported them. Cover their contiguous append with stock XORs;
        # the small UI carrier never becomes an independently embedded literal.
        if content.natives:
            modified_native = bytearray()
            for part in content.natives:
                _check(checkpoint)
                changed = read(target,part.size,'output_changed')
                require(sha256(changed).hexdigest()==part.sha256,'output_changed')
                modified_native.extend(changed)
            revised.update(modified_native)
            for offset,count in segments(len(modified_native)):
                _check(checkpoint)
                native_offset = ICNS.offset+offset
                original.seek(native_offset)
                previous = read(original,count,'source_changed')
                current = modified_native[offset:offset+count]
                wire.write(b'X'+pack('<QI',native_offset,count)+_xor(previous,current))
                advance(count)

        for span in spans:
            _check(checkpoint)
            movie = movies[span.name]
            first,last = movie['clip_byte_interval']
            original.seek(movie['offset'])
            raw = read(original,movie['extent'],'source_changed')
            require(sha256(raw).hexdigest()==movie['sha256'],'source_changed')
            output = read(target,edited_extents[span.name],'output_changed')
            revised.update(output)
            donor_end = first+span.size
            require(output[:first]==raw[:first] and output[donor_end:]==raw[last:]
                    and sha256(output[first:donor_end]).hexdigest()==span.sha256,'output_changed')
            serial = 0
            for command,source,offset,count in append_operations(movie,span.size):
                _check(checkpoint)
                require(serial==offset and offset+count<=len(output),'invalid_outputs')
                changed = output[offset:offset+count]
                if command==b'A':
                    require(first<=offset<offset+count<=donor_end,'invalid_outputs')
                    wire.write(b'A'+pack('<I',count)+changed)
                else:
                    require(movie['offset']<=source<source+count<=movie['offset']+movie['extent'],'invalid_outputs')
                    relative = source-movie['offset']
                    old = raw[relative:relative+count]
                    wire.write(command+pack('<QI',source,count))
                    if command==b'C':
                        require(old==changed,'output_changed')
                    else:
                        wire.write(_xor(old,changed))
                serial += count
                advance(count)
            require(serial==len(output),'invalid_outputs')
        require(received==output_size and not target.read(1),'output_changed')
        wire.write(b'E')
    return {'original_sha256':baseline.hexdigest(),'output_sha256':revised.hexdigest()}
