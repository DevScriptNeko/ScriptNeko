# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative installer writer for the Ward material cubemap pairs."""

from hashlib import sha256
from pathlib import PurePosixPath
from struct import pack_into, unpack_from
from types import SimpleNamespace

from plugins.vn_unity_container.serialized import SerializedArchiveCodec, VARIANT as SERIALIZED
from scriptneko.game_patches.delta_shifted_xor import exact
from scriptneko.game_patches.oxenfree_sharedassets7_stock import append_extents, encode, exact_stock_prefix
from scriptneko.game_patches.reader import hash_stream, require
from plugins.vn_unity_container.exact_textures import level_size


PROFILE, RELEASE = ('profile_ward_scene_cubemaps:windows-steam-697650-native-title-and-scene-cubemaps', '1.0.0')
SLOTS = {'sharedassets51.assets': (48, 'sky_cube', 1024, 10, '4af8c322339b38d86aa44381e5c39477330b099bb568076cc679b9461934cb25'), 'sharedassets102.assets': (39, 'ToonLit', 64, 3, 'e09e678b617a5f8ccbb82d543448cf5b5e2a173f41122bba261811ea9cb0c927')}
STREAM_OFFSET_FIELD = 72
UNITY = '5.6.4p4'


DATA = 'The25thWard_Data/'
SKY = DATA+'sharedassets51.assets'
RAMP = DATA+'sharedassets102.assets'
STOCK = {
    SKY: {'size':4487396,'sha256':'f69885f51c76c6f5006287e7dc841cb1cc5d5fd177f0d5e48f345bd4309c8382'},
    SKY+'.resS': {'size':10049648,'sha256':'ad1f3aebcea58ddacc18b85de3bfc14f9a8b9bd9930b305e6ec43ff31c233415'},
    RAMP: {'size':378176,'sha256':'3ba7190e341147f743b82fd8e3a3884b9479f98133603743f9dea0cd10b296bf'},
    RAMP+'.resS': {'size':447852,'sha256':'cf2af3971949c98750a53a113079167ce556f0ea31c1bf782bdeb44f004ea0d8'},
}
CONFIG = {'variant':SERIALIZED,'unity_version':UNITY}


def other(name):
    return name.removesuffix('.resS') if name.endswith('.resS') else name+'.resS'


def selected(profile, plan, outputs, extras):
    if (profile.get('profile_id'),profile.get('version'))!=(PROFILE,RELEASE):
        return False
    require(not extras, 'invalid_outputs')
    found = {row['name']:row for row in plan['files']}
    require(len(found)==len(plan['files']) and found.keys()==outputs.keys(),'invalid_outputs')
    for name,row in found.items():
        result = outputs[name]
        require(row['path']==name,'invalid_outputs')
        if name in STOCK:
            require(other(name) in found and {key:row[key] for key in ('size','sha256')}==STOCK[name],'source_changed')
        if any(result[key]!=row[key] for key in ('size','sha256')):
            require(name in STOCK,'invalid_outputs')
            peer = other(name)
            require(outputs[peer]['size']>found[peer]['size'] and result['size']>row['size'],'invalid_outputs')
    return True


def resource_extents(asset, source, after, stock_side, after_side, after_size, check):
    identity,_,width,fmt,descriptor = SLOTS[PurePosixPath(asset).name]
    stock_size,side_size = STOCK[asset]['size'],STOCK[asset+'.resS']['size']
    codec = SerializedArchiveCodec(SimpleNamespace(check=check))
    prior,current = (codec.inspect(handle,CONFIG) for handle in (source,after))
    first = prior.state.data_offset
    require(prior.state.format==current.state.format==17 and current.state.data_offset==first
            and len(prior.state.records)==len(current.state.records)
            and prior.state.size==stock_size and current.state.size==after_size,'output_changed')
    exact_stock_prefix(source,after,first,stock_size-first,check)
    exact_stock_prefix(stock_side,after_side,0,side_size,check)
    header = bytearray(prior.state.prefix)
    pack_into('>I',header,4,after_size)
    native_spans,side_spans = [(0,0,stock_size)],[(0,0,side_size)]
    for old,new in zip(prior.state.records,current.state.records,strict=True):
        check()
        if old==new:
            continue
        require((old.class_id,old.path_id,old.size)==(89,identity,188) and old.size==new.size
                and (old.class_id,old.path_id,old.type_id,old.ordinal,old.offset_field,old.size_field)
                  ==(new.class_id,new.path_id,new.type_id,new.ordinal,new.offset_field,new.size_field),'output_changed')
        start,destination = first+old.relative_offset,first+new.relative_offset
        old_raw,new_raw = exact(source,start,old.size),exact(after,destination,new.size)
        at = STREAM_OFFSET_FIELD
        old_struct,new_struct = old_raw[:at]+old_raw[at+4:],new_raw[:at]+new_raw[at+4:]
        require(sha256(old_struct).hexdigest()==descriptor and old_struct==new_struct,'output_changed')
        old_offset,count = unpack_from('<II',old_raw,at)
        next_offset, = unpack_from('<I',new_raw,at)
        require(count==6 * sum(level_size(edge, edge, fmt) for edge in (width >> i for i in range(width.bit_length()))) and old_offset<=side_size-count
                and next_offset>=side_size and destination>=stock_size,'output_changed')
        pack_into('<I',header,old.offset_field,new.relative_offset)
        native_spans.append((start,destination,old.size))
        side_spans.append((old_offset,next_offset,count))
    require(len(native_spans)==len(side_spans)==2 and bytes(header)==current.state.prefix,'output_changed')
    return native_spans,side_spans


def write(profile,item,original,target,companion,companion_target,companion_output,destination,checkpoint=None):
    name = item['name']
    require((profile.get('profile_id'),profile.get('version'))==(PROFILE,RELEASE)
            and name in STOCK and name==item['path'] and item['original']==STOCK[name],'source_changed')
    check = checkpoint or (lambda:None)
    peers = {name:(original,target,item['output']),other(name):(companion,companion_target,companion_output)}
    asset = name.removesuffix('.resS')
    side = asset+'.resS'
    for key,(stock,revised,result) in peers.items():
        stock.seek(0)
        require(hash_stream(stock,STOCK[key]['size'],check)==STOCK[key],'source_changed')
        revised.seek(0)
        require(hash_stream(revised,STOCK[key]['size']+5*1024**2,check)==result,'output_changed')
    stock_asset,new_asset,asset_info = peers[asset]
    stock_side,new_side,side_info = peers[side]
    assets,resources = resource_extents(asset,stock_asset,new_asset,stock_side,new_side,asset_info['size'],check)
    extents = {asset:append_extents(new_asset,assets,asset_info['size'],7),
               side:append_extents(new_side,resources,side_info['size'],3)}
    return encode(original,target,destination,STOCK[name],item['output'],extents[name],check)
