# SPDX-License-Identifier: GPL-3.0-only
"""Issue stock-dependent deltas for the exact bilingual Hou+ 1.6 static recipes."""

from dataclasses import dataclass, replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from struct import pack_into

from plugins.vn_mgscript.compiled import MGScriptCompiled
from plugins.vn_mgscript.interface import MGScriptInterface
from plugins.vn_unity_container import hou_chapter_jump_labels as menus, hou_scene_labels
from plugins.vn_unity_container.exact_textures import describe
from plugins.vn_unity_container.serialized import SerializedArchiveCodec, VARIANT as SERIALIZED
from scriptneko.game_assets.contracts import MAX_IMAGE_BYTES
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches import (delta, delta_shifted_xor, large_texture_shrink_transport,
                                     short_stock_large_growth)
from scriptneko.game_patches.higurashi_later_stock import script_stock as wire
from scriptneko.game_patches.norco_full_stock_delta import balanced, widths
from scriptneko.game_patches.reader import require


VERSION='1.6.0'
RELEASE={f'profile_higurashi_hou_plus_extended_menu:windows-steam-2491040-{lang}-full-static':lang
         for lang in ('en','ja')}
ROSTER_PIN='9325a5f00b6baeaf689403d985788f3fe8ba35c7baba64c48cb0a9b755686530'
ASSET=hou_scene_labels.ASSET
RESOURCES='HigurashiEp10_Data/resources.assets'
GROUPS=frozenset((ASSET,RESOURCES))
SERIALIZED_CFG={'variant':SERIALIZED,'unity_version':'2019.4.40f1'}
LABELS=frozenset(hou_scene_labels.MEMBERS)|frozenset(menus.MEMBERS)
TABLES={'tips.txt':'tips','fragmentdata.txt':'fragments','musicroom.txt':'music'}
LIMIT=256*2**20
RASTER_EXTREMES={codec.ALGORITHM:codec for codec in
                 (large_texture_shrink_transport,short_stock_large_growth)}


@dataclass(frozen=True,slots=True)
class Changed:
    decision: wire.Decision
    copies: tuple

    @property
    def algorithm(self):
        return self.decision.algorithm


def locale_of(profile):
    return RELEASE.get(profile.get('profile_id')) if profile.get('version')==VERSION else None


def roster():
    data=Path(__file__).with_name('hou-plus-gameplay-stock-roster.json').read_bytes()
    require(sha256(data).hexdigest()==ROSTER_PIN,'source_changed')
    return json.loads(data)


def open_file(path):
    require(isinstance(path,Path) and path.is_absolute(),'invalid_outputs')
    return open_readonly(path.parent,path.name,prevent_changes=True,writable_parents=True)


def exact_equality(old,new,old_offset,new_offset,count,check):
    for relative in range(0,count,delta.CHUNK):
        check()
        width=min(delta.CHUNK,count-relative)
        require(delta_shifted_xor.exact(old,old_offset+relative,width)==
                delta_shifted_xor.exact(new,new_offset+relative,width),'output_changed')


def serialized(scope,old,new,before_size,after_size,locale,check):
    reader=SerializedArchiveCodec()
    left,right=(reader.inspect(stream,SERIALIZED_CFG) for stream in (old,new))
    before,after=left.state,right.state
    require(before.format==after.format==21
            and before.data_offset==after.data_offset and (before.size,after.size)==(before_size,after_size)
            and len(left.members)==len(right.members),'output_changed')
    amended=bytearray(before.prefix)
    pack_into('>I',amended,4,after_size)
    changed=[]
    donor=[]
    for prior,updated in zip(left.members,right.members,strict=True):
        check()
        a,b=prior.state,updated.state
        require(prior.key==updated.key and prior.name==updated.name,'output_changed')
        if a==b:
            continue
        require(a==replace(b,relative_offset=a.relative_offset,size=a.size)
                and b.relative_offset>=before_size-before.data_offset and b.size>0,'output_changed')
        original=reader.read(old,before.data_offset+a.relative_offset,a.size)
        rendered=reader.read(new,after.data_offset+b.relative_offset,b.size)
        if a.class_id==114 and scope==ASSET and prior.name in LABELS:
            selected=('en','ja').index(locale)
            previous,old_head,old_tail=menus.fields(original)
            localized,new_head,new_tail=menus.fields(rendered)
            require(old_head==new_head and old_tail==new_tail and localized[1-selected]==previous[1-selected]
                    and localized[selected]!=previous[selected],'output_changed')
        else:
            require(a.class_id==28 and len(original)==len(rendered),'output_changed')
            texture=describe(original[:73728],SERIALIZED_CFG['unity_version'],len(original))
            edited=describe(rendered[:73728],SERIALIZED_CFG['unity_version'],len(rendered))
            at=texture.pixel_offset
            if texture.stream_path:
                require(texture==replace(edited,stream_offset=texture.stream_offset)
                        and edited.stream_offset>texture.stream_offset,'output_changed')
                expected=bytearray(original)
                pack_into('<I',expected,at,edited.stream_offset)
                require(expected==rendered,'output_changed')
                donor.append((texture.stream_offset,edited.stream_offset,texture.byte_count))
            else:
                require(texture==edited and original[:at]==rendered[:at]
                        and original[at+texture.byte_count:]==rendered[at+texture.byte_count:],'output_changed')
        pack_into('<I',amended,a.offset_field,b.relative_offset)
        pack_into('<I',amended,a.size_field,b.size)
        changed.append((b.relative_offset,b.size))
    require(changed and amended==after.prefix,'output_changed')
    cursor=before_size-before.data_offset
    for offset,count in sorted(changed):
        pad=(-cursor)%8
        require(offset==cursor+pad and reader.read(new,after.data_offset+cursor,pad)==bytes(pad),'output_changed')
        cursor=offset+count
    require(after.data_offset+cursor==after_size,'output_changed')
    exact_equality(old,new,before.data_offset,before.data_offset,before_size-before.data_offset,check)
    return ((before.data_offset,before.data_offset,before_size-before.data_offset),),tuple(sorted(donor,key=lambda row:row[1]))


def streamed(old,new,before,after,donors,check):
    exact_equality(old,new,0,0,before,check)
    spans=[(0,0,before)]
    cursor=before
    for source,destination,count in donors:
        pad=(-cursor)%4
        require(destination==cursor+pad and 0<=source<=before-count and destination+count<=after,'output_changed')
        if pad:
            require(delta_shifted_xor.exact(new,cursor,pad)==bytes(pad),'output_changed')
        for offset in range(0,count,delta.BLOCK):
            check()
            width=min(delta.BLOCK,count-offset)
            previous=delta_shifted_xor.exact(old,source+offset,width)
            current=delta_shifted_xor.exact(new,destination+offset,width)
            spans.extend((source+offset+a,destination+offset+b,n) for a,b,n in wire.aligned_ends(previous,current))
        cursor=destination+count
    require(cursor==after,'output_changed')
    return tuple(spans)


def text_contract(name,old,new,locale):
    opposite='ja' if locale=='en' else 'en'
    if name.endswith('.mg'):
        codec=MGScriptCompiled()
        config={'variant':'mgsc1-native-bilingual-v1','contract':'2491040','language':locale}
    else:
        codec=MGScriptInterface()
        config={'table':TABLES[Path(name).name],'language':locale}
    before,after=(codec.parse(raw,config) for raw in (old,new))
    require(len(before.units)==len(after.units),'output_changed')
    changes={}
    for a,b in zip(before.units,after.units,strict=True):
        require(a==replace(b,source=a.source),'output_changed')
        if a.source!=b.source:
            changes[a.key]=b.source
    require(changes and codec.render(before,changes,config)==new,'output_changed')
    require(codec.parse(old,config|{'language':opposite}).units==codec.parse(new,config|{'language':opposite}).units,
            'output_changed')


def prepare(profile,plan,outputs,originals,extras,check):
    locale=locale_of(profile)
    require(locale is not None and not extras and tuple(profile['source_locales'])==(locale,), 'patch_scope')
    admitted=roster()
    trusted=admitted['shared']|admitted['passthrough'][locale]
    entries=plan['files']
    require(0<len(entries)<=len(trusted)==1621 and len({row['name'] for row in entries})==len(entries), 'patch_scope')
    require(all(row['name']==row['path'] and trusted.get(row['name'])==[row['size'],row['sha256']] for row in entries),
            'source_changed')
    planned={}
    for row in entries:
        check()
        name=row['name']
        target=outputs[name]
        a,b=row['size'],target['size']
        if (a,row['sha256'])==(b,target['sha256']):
            continue
        require(not name.endswith('.mp4'),'patch_scope')
        if name in GROUPS or name.removesuffix('.resS') in GROUPS:
            require(delta.BLOCK<=a<b<=LIMIT,'output_changed')
            algorithm,shape=delta.ALGORITHM,'shifted-blocks'
        else:
            extreme=next((codec for codec in RASTER_EXTREMES.values()
                          if name.endswith('.png') and codec.valid_sizes(a,b)),None)
            if extreme is not None:
                algorithm,shape=extreme.ALGORITHM,'large-raster-resize'
            elif name.endswith(('.png','.jpg')) and max(a,b)>wire.MAX_BYTES:
                require(max(a,b)<=min(MAX_IMAGE_BYTES,delta.MAX_BYTES),'output_changed')
                widths(a,b)
                algorithm,shape=delta.ALGORITHM,'balanced-blocks'
            else:
                algorithm,shape=wire.select_dialect(a,b)
        planned[name]=wire.Decision(name,a,row['sha256'],b,target['sha256'],algorithm,shape)
    spans={}
    for name in GROUPS:
        sidecar=name+'.resS'
        if name not in planned:
            require(sidecar not in planned,'patch_scope')
            continue
        asset=planned[name]
        with open_file(originals[name]) as original,open_file(outputs[name]['path']) as revised:
            spans[name],donors=serialized(name,original,revised,asset.stock_size,asset.target_size,locale,check)
        require(bool(donors)==(sidecar in planned),'patch_scope')
        if donors:
            side=planned[sidecar]
            with open_file(originals[sidecar]) as original,open_file(outputs[sidecar]['path']) as revised:
                spans[sidecar]=streamed(original,revised,side.stock_size,side.target_size,donors,check)
    algorithms={row.algorithm for row in planned.values()}
    runtime='1.22.0' if algorithms & RASTER_EXTREMES.keys() else wire.runtime_for(tuple(algorithms) or (delta.ALGORITHM,))
    return runtime,{name:Changed(row,spans.get(name,())) for name,row in planned.items()}


def write(selection,profile,item,original,target,output,checkpoint):
    decision=selection.decision
    name=item['name']
    before,after=decision.stock_size,decision.target_size
    require(name==item['path']==decision.name and item['payload']['algorithm']==decision.algorithm
            and item['original']=={'size':before,'sha256':decision.stock_sha256}
            and item['output']=={'size':after,'sha256':decision.target_sha256},'invalid_outputs')
    extreme=RASTER_EXTREMES.get(decision.algorithm)
    if extreme is not None:
        require(name.endswith('.png'),'patch_scope')
        result=extreme.encode(original,target,output,original_size=before,output_size=after,checkpoint=checkpoint)
        require(result['literal_bytes']==0 and result['original_sha256']==decision.stock_sha256
                and result['output_sha256']==decision.target_sha256,'output_changed')
        return result
    copies=selection.copies
    if name.endswith(('.mg','.txt')) or decision.algorithm!=delta.ALGORITHM:
        left=wire.authenticated_bytes(original,before,decision.stock_sha256,'source_changed')
        right=wire.authenticated_bytes(target,after,decision.target_sha256,'output_changed')
        if name.endswith(('.mg','.txt')):
            text_contract(name,left,right,locale_of(profile))
        for codec in wire.SHORT_DIALECTS:
            if codec.ALGORITHM==decision.algorithm:
                payload=codec.encode(left,right)
                checkpoint()
                require(output.write(payload)==len(payload),'invalid_outputs')
                return {'literal_bytes':0,'original_sha256':decision.stock_sha256,'output_sha256':decision.target_sha256}
        copies=wire.aligned_ends(left,right)
    if not copies and decision.block_shape=='shifted-blocks':
        # Loose raster files have already been reconstructed by their native
        # codec. An exact common prefix offers a stock anchor if available.
        length=min(before,after,delta.BLOCK)
        if delta_shifted_xor.exact(original,0,length)==delta_shifted_xor.exact(target,0,length):
            copies=((0,0,length),)
    if copies and decision.block_shape=='shifted-blocks':
        result=delta_shifted_xor.encode(original,target,output,before,after,copies,checkpoint)
    else:
        result=balanced(original,target,output,before,after,checkpoint)
    require(result['literal_bytes']==0 and result['original_sha256']==decision.stock_sha256
            and result['output_sha256']==decision.target_sha256,'output_changed')
    return result
