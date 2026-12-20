# SPDX-License-Identifier: GPL-3.0-only
"""Verified stock transport for No Sleep 1.20 fixed-layout graphics."""
from hashlib import sha256
from pathlib import Path
from io import BytesIO
from struct import pack_into

from scriptneko.game_library.paths import open_readonly
from . import delta,delta_shifted_xor,short_stock_delta,short_resize_stock_delta,midblock_window
from .nosleep_fixed_sources import BUNDLES,WINDOWS,FILES,CATALOG_GROUP
from .errors import PatchError
from .reader import require

LOCALES=('en','ja','zh-cn','zh-tw')
IDS=frozenset(f'profile_nosleep_english_ui:{k}-fixed-textures' for k in LOCALES)
BUILTIN,CATALOG,FINGERPRINT,SETTINGS=CATALOG_GROUP

TIMELINE_IDS=frozenset(f'profile_nosleep_english_ui:{k}-timeline-roles' for k in LOCALES)

OPTIONAL_E4_IDS=frozenset(f'profile_nosleep_english_ui:{k}-optional-e4' for k in LOCALES)

def supports(profile):
    if profile.get('version')=='1.22.0':
        return profile.get('profile_id') in OPTIONAL_E4_IDS
    if profile.get('version')=='1.21.0':
        return profile.get('profile_id') in TIMELINE_IDS
    return profile.get('version')=='1.20.0' and profile.get('profile_id') in IDS

def authorized(profile,name):
    return supports(profile) and name in FILES and (name in BUNDLES or name in (CATALOG,FINGERPRINT) or WINDOWS.get(name))

def algorithm(name,path,before,after):
    a,b=before['size'],after['size']
    require(path==name and FILES[name]==(a,before['sha256']) and type(b) is int and 0<b<=768*1024**2,'invalid_outputs')
    require(name in BUNDLES or a==b,'invalid_outputs')
    if a<delta.BLOCK:
        if b==a:return short_stock_delta.ALGORITHM
        require(short_resize_stock_delta.valid_sizes(a,b),'invalid_outputs')
        return short_resize_stock_delta.ALGORITHM
    if midblock_window.valid_sizes(a,b):return midblock_window.ALGORITHM
    require(b>=delta.BLOCK and (a>=2*delta.BLOCK or b<=a or (b%delta.BLOCK)<=a-delta.BLOCK),'invalid_outputs')
    return delta.ALGORITHM

def pixels(source,name):
    from plugins.vn_unity_container.nosleep_builtin import NoSleepFixed,positions
    from plugins.vn_unity_container.nosleep_complete import NoSleepAllLarge
    count,large=BUNDLES[name]
    codec=NoSleepAllLarge() if large else NoSleepFixed()
    index=codec.inspect(source,{'variant':codec.variant})
    require(len(index.members)==count,'source_changed')
    if large:
        nodes={n.name.decode('ascii'):n for n in index.state.outer.state.nodes}
        pairs=((nodes[m.state.pixel_file].offset+m.state.pixel_offset,m.state) for m in index.members)
    else:
        pairs=((start,m.state) for start,m in positions(index).values())
    return [(start,start+record.layout.byte_count,False) for start,record in pairs]

def captured(path,evidence):
    path=Path(path)
    size=evidence['size']
    require(type(size) is int and 0<size<=4*1024**2,'invalid_outputs')
    with open_readonly(path.parent,path.name,prevent_changes=True,writable_parents=True) as f:
        body=f.read(size+1)
    require(len(body)==size and sha256(body).hexdigest()==evidence['sha256'],'output_changed')
    return body

def catalog_check(plan,outputs,originals):
    group={r['name']:r for r in plan['files'] if r['name'] in CATALOG_GROUP}
    if not group:return
    require(set(group)==set(CATALOG_GROUP),'invalid_outputs')
    for n,item in group.items():
        require(item['path']==n and (item['size'],item['sha256'])==FILES[n],'invalid_outputs')
    changed={n for n in group if outputs[n]['sha256']!=group[n]['sha256']}
    if not changed:return
    require(BUILTIN in changed and SETTINGS not in changed,'invalid_outputs')
    from plugins.vn_unity_container.nosleep_builtin import NoSleepFixedBuiltin
    from plugins.vn_unity_container.nosleep_builtin import VARIANT
    from plugins.vn_unity_container.nosleep_catalog import Catalog
    from scriptneko.sdk import NativePackageContext
    original=bytearray(captured(originals[CATALOG],group[CATALOG]))
    desired=Catalog(bytes(original)).target(BUILTIN)
    revised={n:BytesIO(captured(outputs[n]['path'],outputs[n])) for n in group}
    result=NoSleepFixedBuiltin().inspect(revised,{'variant':VARIANT,'bundle_file':BUILTIN},
                                        context=NativePackageContext('en','pl'))
    pack_into('<I',original,desired.crc_offset,result.state.crc)
    pack_into('<I',original,desired.size_offset,outputs[BUILTIN]['size'])
    require(bytes(original)==revised[CATALOG].getvalue(),'output_changed')

def physical(original,target,name,check):
    pos=0
    size=FILES[name][0]
    for start,length in (*WINDOWS[name],(size,0)):
        check()
        require(pos<=start<=size-length,'invalid_outputs')
        while pos<start:
            n=min(delta.CHUNK,start-pos)
            require(delta_shifted_xor.exact(original,pos,n)==delta_shifted_xor.exact(target,pos,n),'output_changed')
            pos+=n
        pos=start+length

def write(item,original,target,output,check,report):
    from . import nosleep_hdr_stock
    name=item['name']
    before,after=item['original'],item['output']
    a,b=before['size'],after['size']
    selected=algorithm(name,item['path'],before,after)
    require(item['payload']['algorithm']==selected,'invalid_outputs')
    require(original.seek(0,2)==a and target.seek(0,2)==b,'output_changed')
    copies=None
    if name in BUNDLES:
        copies=nosleep_hdr_stock.copy_spans(name,original,target,check,ordinary=True,
                                             cubes=name in nosleep_hdr_stock.CUBES,regular=True)
    elif name in WINDOWS:
        physical(original,target,name,check)
    else:
        require(name in (CATALOG,FINGERPRINT),'invalid_outputs')
    if selected==delta.ALGORITHM and copies:
        result=delta_shifted_xor.encode(original,target,output,a,b,copies,check)
    elif selected==delta.ALGORITHM:
        from gzip import GzipFile
        from struct import pack
        require(a==b and a>=2*delta.BLOCK,'invalid_outputs')
        left,right=sha256(),sha256()
        with GzipFile(fileobj=output,mode='wb',mtime=0,filename='',compresslevel=6) as wire:
            wire.write(delta.MAGIC+pack('<QQ',a,b))
            at=0
            while at<a:
                check()
                size=delta.BLOCK if a-at>=2*delta.BLOCK else a-at
                x,y=[delta_shifted_xor.exact(f,at,size) for f in (original,target)]
                left.update(x)
                right.update(y)
                if x==y and size==delta.BLOCK:
                    wire.write(b'C'+pack('<QI',at,size))
                else:
                    wire.write(b'X'+pack('<QI',at,size)+delta._xor(x,y))
                at+=size
            wire.write(b'E')
        result=dict(original_sha256=left.hexdigest(),output_sha256=right.hexdigest(),literal_bytes=0)
    else:
        codecs={c.ALGORITHM:c for c in (short_stock_delta,short_resize_stock_delta,midblock_window)}
        x=delta_shifted_xor.exact(original,0,a)
        y=delta_shifted_xor.exact(target,0,b)
        data=codecs[selected].encode(x,y)
        require(output.write(data)==len(data),'invalid_outputs')
        result=dict(original_sha256=sha256(x).hexdigest(),output_sha256=sha256(y).hexdigest(),literal_bytes=0)
    require(result['literal_bytes']==0 and result['original_sha256']==before['sha256'] and
            result['output_sha256']==after['sha256'],'output_changed')
    if report:report(b)
    return result
