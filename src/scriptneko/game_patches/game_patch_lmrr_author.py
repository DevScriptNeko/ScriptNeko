# SPDX-License-Identifier: GPL-3.0-only
"""Author the optional LMRR typed package using only the two approved editor values."""

from io import BytesIO
import json
from pathlib import Path
import re
from struct import unpack_from
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile, ZIP_STORED

from scriptneko.game_library.paths import GameLibraryPathError, open_readonly
from . import delta_shifted_xor, lmrr_csv_derived as route, short_stock_delta
from .branding import normalize_branding
from .embedded import write_executable
from .game_patch_lmrr_resource import resource
from .package_build import _profile, _readme
from .reader import hash_stream, validate_manifest

n=route.n
PROFILE=(route.PROFILE,'1.0.0')


def selected(profile):
    # The reserved identity is handled here even on a version mismatch.
    return profile.get('profile_id')==PROFILE[0]


def digest_file(path,maximum,checkpoint):
    with open_readonly(path.parent,path.name,prevent_changes=True,writable_parents=True) as stream:
        return hash_stream(stream,maximum,checkpoint)


def freeze(path,expected,checkpoint):
    expected=route.identity(expected)
    with open_readonly(path.parent,path.name,prevent_changes=True,writable_parents=True) as stream:
        original=hash_stream(stream,expected['size'],checkpoint)
        route.require(original==expected,'source_changed')
        stream.seek(0)
        raw=stream.read(expected['size']+1)
    route.require(n.identity(raw)==expected,'source_changed')
    return raw


def extract_values(old,exported,checkpoint):
    stock,table,node=n.unpack_stock(old,checkpoint)
    route.require(n.OLD_CAB[0]<len(exported)<=n.BUNDLE_LIMIT and exported[:24]==old[:24],'invalid_outputs')
    size,stored,expanded,flags=unpack_from('>QIII',exported,24)
    route.require(size==len(exported) and 0<stored<=4096 and 0<expanded<=4096 and flags==0x243
                  and exported[44:48]==bytes(4),'invalid_outputs')
    physical=(48+stored+15)//16*16
    route.require(exported[48+stored:physical]==bytes(physical-48-stored),'invalid_outputs')
    meta=n._decode_python(exported[48:48+stored],expanded,4096,checkpoint)
    count,=unpack_from('>i',meta,16)
    route.require(83<=count<=87 and meta[:16]==bytes(16) and meta[20:840]==table,'invalid_outputs')
    end=20+count*10
    route.require(len(meta)==end+24+len(node) and meta[end+24:]==node,'invalid_outputs')
    members,start,cab_size,kind=unpack_from('>iqqI',meta,end)
    route.require((members,start,kind)==(1,len(stock),4) and len(stock)<cab_size<=n.BUNDLE_LIMIT,'invalid_outputs')
    virtual_size=0
    for offset in range(840,end,10):
        plain,length,method=unpack_from('>IIH',meta,offset)
        route.require(0<length<=n.VIRTUAL_BLOCK_CAP and (plain,method)==(length,0),'invalid_outputs')
        virtual_size+=length
    route.require(virtual_size==cab_size,'invalid_outputs')
    old_size=len(old)-n.PHYSICAL_START
    route.require(exported[physical:physical+old_size]==old[n.PHYSICAL_START:],'invalid_outputs')
    authored=exported[physical+old_size:]
    route.require(len(authored)==cab_size,'invalid_outputs')
    values={}
    for key,field in n.FIELDS.items():
        offset,length=unpack_from('<QI',authored,field.layout_slot)
        if (offset,length)==(field.data_offset,field.size):
            continue
        first=n.CAB_DATA+offset
        route.require(first>=len(stock) and 16<=length<=len(authored)-first,'invalid_outputs')
        asset=authored[first:first+length]
        textsize,=unpack_from('<i',asset,12)
        route.require(3<=textsize<=len(asset)-16 and asset[16:19]==b'\xef\xbb\xbf','invalid_outputs')
        raw=asset[19:16+textsize]
        label=f'"{key}"' if key=='text17380' else key
        matches=re.findall(rb'(?m)^'+re.escape(label.encode('ascii'))+rb';"""([^"\r\n]+)"""(?=\r?$)',raw)
        route.require(len(matches)==1,'invalid_outputs')
        values[key]=matches[0].decode('utf-8')
    return n.validate_values(values)


def wire_for(path,old,target,checkpoint):
    if len(old)==32:
        path.write_bytes(short_stock_delta.encode(old,target))
    else:
        length=next((i for i,(before,after) in enumerate(zip(old,target)) if before!=after),0)
        route.require(length>0,'output_changed')
        with path.open('xb') as wire:
            details=delta_shifted_xor.encode(BytesIO(old),BytesIO(target),wire,len(old),len(target),[(0,0,length)],checkpoint)
        route.require(not details['literal_bytes'],'invalid_outputs')
        with path.open('rb') as wire:
            route.count_wire(wire,len(old),len(target),checkpoint)
    return path


def build(destination,*,plan,outputs,originals,profile,locale,branding,checkpoint=None,on_progress=None,
          extras=None,font_notice=None,kunado_ofl_notice=None,**host_context):
    route.require((profile.get('profile_id'),profile.get('version'))==PROFILE,'invalid_profile')
    route.require(not extras and not font_notice and not kunado_ofl_notice,'invalid_outputs')
    branding=normalize_branding(branding)
    route.require(not branding.get('banner') and not branding.get('icon'),'invalid_outputs')
    destination=Path(destination)
    route.require(destination.is_absolute() and not destination.exists(),'invalid_output')
    checkpoint=n.checkpoint_or_noop(checkpoint)
    files=plan['files']
    baselines={entry['name']:(entry['size'],entry['sha256']) for entry in files if entry['path']==entry['name']}
    route.require(len(files)==len(n.STOCK) and baselines==n.STOCK and originals.keys()==n.STOCK.keys(),'source_changed')
    roster={row['name']:row for row in outputs}
    route.require(len(roster)==len(outputs)==len(n.STOCK) and roster.keys()==n.STOCK.keys(),'invalid_outputs')
    try:
        stock={name:freeze(path,n.STOCK[name],checkpoint) for name,path in originals.items()}
        for name in stock.keys()-{n.OLD_BUNDLE}:
            row=roster[name]
            expected=n.stock_identity(name)
            route.require({k:row[k] for k in ('size','sha256')}==expected
                          and digest_file(row['path'],expected['size'],checkpoint)==expected,'output_changed')
        item=roster[n.OLD_BUNDLE]
        route.require(n.OLD_CAB[0]<item['size']<=n.BUNDLE_LIMIT,'invalid_outputs')
        exported=freeze(item['path'],(item['size'],item['sha256']),checkpoint)
        values=extract_values(stock[n.OLD_BUNDLE],exported,checkpoint)
    except (OSError,ValueError,GameLibraryPathError) as error:
        raise route.PatchError('invalid_outputs') from error
    name,bundle,catalogue,sidecar,_=n.render(stock[n.OLD_BUNDLE],stock[n.CATALOG],stock[n.SIDECAR],values,checkpoint)
    route.require(bundle==exported,'output_mismatch')
    installer,runtime,notices=resource()
    companions={n.CATALOG:catalogue,n.SIDECAR:sidecar}
    manifest=dict(schema_version=1,runtime_version=route.RUNTIME,release_id=uuid4().hex,
                  branding=branding,locale=locale,profile=_profile(profile),plan=plan,files=[],extras=[])
    with TemporaryDirectory(prefix='lmrr-typed-author-',dir=destination.parent) as tmp:
        room=Path(tmp)
        members={}
        for index,row in enumerate(files):
            path=row['name']
            original=n.stock_identity(path)
            revised=n.identity(companions[path]) if path in companions else original
            payload=None
            if path in companions:
                inner=f'payload/{index:04d}.snd'
                wire=wire_for(room/f'wire-{index}',stock[path],companions[path],checkpoint)
                members[inner]=wire
                payload=dict(path=inner,algorithm=route.ALGORITHMS[path],
                             **digest_file(wire,n.CATALOG_LIMIT,checkpoint))
            manifest['files'].append(dict(name=path,path=path,original=original,output=revised,payload=payload))
        edit_payload=route.encode_values(values)
        typed=room/'approved-values.json'
        typed.write_bytes(edit_payload)
        extra_payload=dict(path='extras/0000.bin',**n.identity(edit_payload))
        manifest['extras']=[dict(path=name,stock_source=n.OLD_BUNDLE,output=n.identity(bundle),payload=extra_payload)]
        route.validate(manifest)
        validate_manifest(dict(manifest,runtime_version='1.7.0',extras=[
            dict(path=name,output=n.identity(edit_payload),payload=extra_payload)]))
        raw_manifest=room/'patch.json'
        raw_manifest.write_bytes(json.dumps(manifest,ensure_ascii=False,sort_keys=True).encode())
        members.update({'extras/0000.bin':typed,'patch.json':raw_manifest})
        executable=room/'ScriptNekoPatcher.exe'
        write_executable(installer,members,executable,expected_runtime=runtime,checkpoint=checkpoint)
        with destination.open('xb') as stream, ZipFile(stream,'w',compression=ZIP_STORED) as archive:
            archive.write(executable,executable.name)
            archive.writestr('README.txt',_readme(manifest,notices))
    return digest_file(destination,100*1024**2,checkpoint) | dict(changed_files=3,
        payload_size=sum(row['payload']['size'] for row in manifest['files'] if row['payload'])+len(edit_payload),
        runtime_version=route.RUNTIME)
