# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative installer encoding for the exact oversized OXENFREE source pair."""

from gzip import GzipFile
from hashlib import sha256
from struct import pack, pack_into, unpack_from
from types import SimpleNamespace

from plugins.vn_unity_container.oxenfree_assets import OxenfreeTextureWriter, UNITY
from plugins.vn_unity_container.serialized import SerializedArchiveCodec, VARIANT

from scriptneko.game_patches.delta import BLOCK, CHUNK, MAGIC, _xor
from scriptneko.game_patches.delta_shifted_xor import exact
from scriptneko.game_patches.reader import hash_stream, require


PROFILE = ('profile_oxenfree:windows-388880-desktop-locales-v7-splash','1.7.0')
ASSET = 'OXENFREE_Data/sharedassets7.assets'
SIDE = ASSET+'.resS'
STOCK = {
    ASSET: {'size':1254596,'sha256':'8948814adfcca5737f075ce3b34005a98916c69e61b3f72905277723bcd3026d'},
    SIDE: {'size':190824720,'sha256':'8aef332cf4f31fede83a1569d6ac2a1855c3e94e73f8cec380ec3203f4743eac'},
}
BASE_MAX = 256*1024**2
MAX_SIDE = 382000000+131232+15
MAX_ASSET = 2*1024**2
MAX_UNMAPPED_WIRE_BYTES = 6*1024**2
TEXTURE_CLASS, CUBE_CLASS, CUBE_PATH = 28,89,214
CUBE_OFFSET_FIELD, CUBE_BYTES, CUBE_STOCK_OFFSET = 116,131232,190693488
CFG = {'variant':VARIANT,'unity_version':UNITY}


def selected(profile,plan,outputs):
    side = outputs.get(SIDE)
    if (profile.get('profile_id'),profile.get('version'))!=PROFILE or not side or side['size']<=BASE_MAX:
        return False
    found = {row['name']:row for row in plan['files'] if row['name'] in STOCK}
    require(found.keys()==STOCK.keys() and ASSET in outputs,'invalid_outputs')
    require(all(found[name]['path']==name and {key:found[name][key] for key in ('size','sha256')}==stock
                for name,stock in STOCK.items()),'source_changed')
    require(BASE_MAX<side['size']<=MAX_SIDE and STOCK[ASSET]['size']<outputs[ASSET]['size']<MAX_ASSET,
            'output_changed')
    return True


def asset_body(serialized,handle,index,item):
    return serialized.read(handle,index.state.data_offset+item.state.relative_offset,item.size)


def exact_stock_prefix(stock,target,start,count,check):
    for delta in range(0,count,CHUNK):
        check()
        length = min(CHUNK,count-delta)
        require(exact(stock,start+delta,length)==exact(target,start+delta,length),'output_changed')


def asset_extents(stock,target,known_size,check):
    serialized = SerializedArchiveCodec(SimpleNamespace(check=check))
    original,revised = (serialized.inspect(stream,CFG) for stream in (stock,target))
    require(original.state.format==revised.state.format==22 and original.state.data_offset==revised.state.data_offset,
            'output_changed')
    require(original.state.size==STOCK[ASSET]['size'] and revised.state.size==known_size,'output_changed')
    require(len(original.members)==len(revised.members),'output_changed')
    count = STOCK[ASSET]['size']-original.state.data_offset
    exact_stock_prefix(stock,target,original.state.data_offset,count,check)
    header = bytearray(original.state.prefix)
    pack_into('>Q',header,24,known_size)
    asset = [(0,0,original.state.size)]
    side = [(0,0,STOCK[SIDE]['size'])]
    textures = 0
    for before,after in zip(original.members,revised.members,strict=True):
        check()
        old,new = before.state,after.state
        require((before.key,before.name,old.path_id,old.class_id,before.size)==
                (after.key,after.name,new.path_id,new.class_id,after.size),'output_changed')
        if old.class_id==TEXTURE_CLASS:
            textures += 1
        if old.relative_offset==new.relative_offset:
            continue
        require(old.class_id==TEXTURE_CLASS or (old.class_id,old.path_id)==(CUBE_CLASS,CUBE_PATH),'output_changed')
        require(0<before.size<=65536,'output_changed')
        body = asset_body(serialized,stock,original,before)
        updated = asset_body(serialized,target,revised,after)
        if old.class_id==TEXTURE_CLASS:
            layout = OxenfreeTextureWriter.describe_texture(body,UNITY,before.size)
            require(layout.stream_path=='sharedassets7.assets.resS' and layout.byte_count>0,'output_changed')
            position,offset,length = layout.pixel_offset,layout.stream_offset,layout.byte_count
        else:
            require(before.size==236 and unpack_from('<QI',body,CUBE_OFFSET_FIELD)==(CUBE_STOCK_OFFSET,CUBE_BYTES),
                    'output_changed')
            position,offset,length = CUBE_OFFSET_FIELD,CUBE_STOCK_OFFSET,CUBE_BYTES
        next_offset, = unpack_from('<Q',updated,position)
        require(offset+length<=STOCK[SIDE]['size'] and next_offset>=STOCK[SIDE]['size'],'output_changed')
        require(body[:position]==updated[:position] and body[position+8:]==updated[position+8:],'output_changed')
        destination = revised.state.data_offset+new.relative_offset
        require(destination>=original.state.size,'output_changed')
        pack_into('<Q',header,old.offset_field,new.relative_offset)
        asset.append((original.state.data_offset+old.relative_offset,destination,before.size))
        side.append((offset,next_offset,length))
    require(textures==67 and len(side)>1 and bytes(header)==revised.state.prefix,'output_changed')
    return asset,side


def append_extents(target,extents,size,padding):
    extents.sort(key=lambda span:span[1])
    cursor = 0
    for _,destination,length in extents:
        require(0<=destination-cursor<=padding,'output_changed')
        require(not any(exact(target,cursor,destination-cursor)),'output_changed')
        cursor = destination+length
    require(cursor==target.seek(0,2)==size,'output_changed')
    return tuple(extents)


def aligned_anchor(position,width,extents,stock_size):
    end = position+width
    offset,coverage = min(position,stock_size-width),0
    for start,destination,count in extents:
        clipped = min(end,destination+count)-max(position,destination)
        if clipped<=coverage:
            continue
        candidate = start+position-destination
        if 0<=candidate<=stock_size-width:
            offset,coverage = candidate,clipped
    return offset,width-coverage


def encode(original,target,output,before,after,extents,check):
    native,alignment = sha256(),0
    copied,residual = 0,0
    with GzipFile(fileobj=output,mode='wb',compresslevel=6,mtime=0,filename='') as wire:
        wire.write(MAGIC+pack('<QQ',before['size'],after['size']))
        position = 0
        while position<after['size']:
            check()
            remaining = after['size']-position
            width = BLOCK if remaining>=2*BLOCK else remaining
            offset,unaligned = aligned_anchor(position,width,extents,before['size'])
            alignment += unaligned
            require(alignment<=MAX_UNMAPPED_WIRE_BYTES,'output_changed')
            current = exact(target,position,width)
            base = exact(original,offset,width)
            native.update(current)
            if width==BLOCK and base==current:
                wire.write(b'C'+pack('<QI',offset,width))
                copied += width
            else:
                wire.write(b'X'+pack('<QI',offset,width)+_xor(base,current))
                residual += width
            position += width
        require(native.hexdigest()==after['sha256'],'output_changed')
        wire.write(b'E')
    return dict(original_sha256=before['sha256'],output_sha256=native.hexdigest(),stock_copy_bytes=copied,
                stock_xor_bytes=residual,literal_bytes=0,unmapped_window_bytes=alignment)


def write(profile,item,original,target,companion,companion_target,companion_output,destination,checkpoint=None):
    name = item['name']
    require((profile.get('profile_id'),profile.get('version'))==PROFILE and name==item['path'] and name in STOCK,
            'invalid_outputs')
    check = checkpoint or (lambda:None)
    streams = {name:(original,target,item['output']),other(name):(companion,companion_target,companion_output)}
    for key,(stock,revised,result) in streams.items():
        stock.seek(0)
        require(hash_stream(stock,STOCK[key]['size'],check)==STOCK[key],'source_changed')
        revised.seek(0)
        require(hash_stream(revised,MAX_ASSET if key==ASSET else MAX_SIDE,check)==result,'output_changed')
    require(item['original']==STOCK[name] and BASE_MAX<streams[SIDE][2]['size']<=MAX_SIDE,'source_changed')
    old_asset,new_asset,asset_info = streams[ASSET]
    old_side,new_side,side_info = streams[SIDE]
    exact_stock_prefix(old_side,new_side,0,STOCK[SIDE]['size'],check)
    asset_maps,side_maps = asset_extents(old_asset,new_asset,asset_info['size'],check)
    extents = {ASSET:append_extents(new_asset,asset_maps,asset_info['size'],7),
               SIDE:append_extents(new_side,side_maps,side_info['size'],15)}
    return encode(original,target,destination,STOCK[name],item['output'],extents[name],check)


def other(name):
    return SIDE if name==ASSET else ASSET
