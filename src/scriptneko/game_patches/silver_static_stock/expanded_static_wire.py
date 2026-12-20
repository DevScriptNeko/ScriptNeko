# SPDX-License-Identifier: GPL-3.0-only
"""Compile validated exact expanded scene edits as stock copies and XOR windows."""

from pathlib import PurePosixPath

from scriptneko.game_patches import midblock_window, short_resize_stock_delta
from scriptneko.game_patches.delta import ALGORITHM, BLOCK
from scriptneko.game_patches.delta_shifted_xor import exact
from scriptneko.game_patches.norco_full_stock_delta import balanced
from scriptneko.game_patches.oxenfree_sharedassets7_stock import encode
from scriptneko.game_patches.reader import require
from scriptneko.sdk import NativePackageContext

from plugins.vn_silver_case_cubemap.expanded_static_scene import SCENES, SilverExpandedStaticScenePackage, scene_config
from .joint_resource_wire import files


PROFILE = ('profile_the_silver_case:windows-steam-476650-expanded-native-static-scenes','2.13.0')
FILES = {name:{'size':value['bytes'],'sha256':value['sha256']}
         for scene in SCENES.values() for name,value in scene['files'].items()}
CONTEXT = NativePackageContext('en','en')


def other(name):
    return name.removesuffix('.resS') if name.endswith('.resS') else name+'.resS'


def selected(profile,plan,outputs,extras):
    if (profile.get('profile_id'),profile.get('version'))!=PROFILE:
        return False
    found = {row['name']:row for row in plan['files']}
    require(not extras and len(found)==len(plan['files']) and found.keys()==outputs.keys(),'invalid_outputs')
    for name,row in found.items():
        original = {key:row[key] for key in ('size','sha256')}
        target = {key:outputs[name][key] for key in original}
        if name not in FILES:
            require(original==target,'invalid_outputs')
            continue
        require(name==row['path'] and other(name) in found,'invalid_outputs')
        require(original==FILES[name],'source_changed')
        require(target['size']>=original['size'],'output_changed')
        if name.endswith('.resS') and original!=target:
            require(outputs[other(name)]['size']>found[other(name)]['size'],'output_changed')
    return True


def needs_short(plan,outputs):
    return any(row['name'] in FILES and row['size']<BLOCK and outputs[row['name']]['size']!=row['size']
               for row in plan['files'])


def needs_midblock(plan,outputs):
    return any(row['name'] in FILES and midblock_window.valid_sizes(row['size'],outputs[row['name']]['size'])
               for row in plan['files'])


def algorithm(name,original,result,*,stock_files=FILES):
    if name not in stock_files:
        require(original==result,'invalid_outputs')
        return ALGORITHM
    require(original==stock_files[name],'source_changed')
    if original['size']<BLOCK and original!=result:
        require(short_resize_stock_delta.valid_sizes(original['size'],result['size']),'output_changed')
        return short_resize_stock_delta.ALGORITHM
    if midblock_window.valid_sizes(original['size'],result['size']):
        return midblock_window.ALGORITHM
    return ALGORITHM


def anchors(asset,side,original,after,before,output):
    old_table,new_table = original.state.asset_index,after.state.asset_index
    start = old_table.state.data_offset
    require(start==new_table.state.data_offset,'output_changed')
    assets = [(0,0,before[asset]['size'])]
    resources = [(0,0,before[side]['size'])]
    for old in original.members:
        changed = after.member(old.key)
        one,two = (table.member(old.key).state for table in (old_table,new_table))
        if one==two:
            continue
        assets.append((start+one.relative_offset,start+two.relative_offset,min(one.size,two.size)))
        if hasattr(old.state,'layout') and old.state.layout.stream_path:
            require(old.state.pixel_file==changed.state.pixel_file==side,'output_changed')
            require(old.state.layout.byte_count==changed.state.layout.byte_count,'output_changed')
            resources.append((old.state.pixel_offset,changed.state.pixel_offset,old.state.layout.byte_count))
    require(len(assets)>1 and output[asset]['size']>before[asset]['size'],'output_changed')
    return {asset:assets,side:resources}


def write(profile,item,original,target,companion,companion_target,companion_output,destination,checkpoint=None,*,
          stock_files=FILES,archive=SilverExpandedStaticScenePackage,config_for=scene_config,profile_id=PROFILE):
    name = item['name']
    require((profile.get('profile_id'),profile.get('version'))==profile_id and name==item['path']
            and name in stock_files and stock_files[name]==item['original'],'source_changed')
    check = checkpoint or (lambda:None)
    peer = other(name)
    stock,edited = {name:original,peer:companion},{name:target,peer:companion_target}
    asset = name.removesuffix('.resS')
    side = asset+'.resS'
    config = config_for(PurePosixPath(asset).name)
    codec = archive()
    check()
    baseline,revised = (codec.inspect(pair,config,context=CONTEXT) for pair in (stock,edited))
    before,result = files(baseline),files(revised)
    require(before=={name:stock_files[name],peer:stock_files[peer]},'source_changed')
    require(result=={name:item['output'],peer:companion_output},'output_changed')
    extents = anchors(asset,side,baseline,revised,before,result)
    dialect = algorithm(name,before[name],result[name],stock_files=stock_files)
    require(item['payload']['algorithm']==dialect,'invalid_outputs')
    check()
    old_size,new_size = before[name]['size'],result[name]['size']
    if dialect!=ALGORITHM:
        encoder = short_resize_stock_delta if dialect==short_resize_stock_delta.ALGORITHM else midblock_window
        changed = exact(target,0,new_size)
        wire = encoder.encode(exact(original,0,old_size),changed)
        require(destination.write(wire) in (None,len(wire)),'output_changed')
        return {'original_sha256':before[name]['sha256'],'output_sha256':result[name]['sha256'],
                'literal_bytes':0,'stock_copy_bytes':0,'stock_xor_bytes':len(changed)}
    final_width = new_size if new_size<2*BLOCK else BLOCK+new_size%BLOCK
    if final_width>old_size:
        counts = balanced(original,target,destination,old_size,new_size,check)
        require(counts['original_sha256']==before[name]['sha256'] and counts['output_sha256']==result[name]['sha256'],'output_changed')
        return counts
    return encode(original,target,destination,before[name],result[name],extents[name],check)
