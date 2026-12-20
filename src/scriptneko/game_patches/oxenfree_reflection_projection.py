# SPDX-License-Identifier: GPL-3.0-only
"""Stock-bound reconstruction for the independent English reflection profile."""
from base64 import b64decode,b64encode
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory
import json

from plugins.vn_oxenfree_mirrors.plugin import PairedCube,GROUPS,HEADER,validate_dds
from plugins.vn_unity_container.oxenfree_contextual import OxenfreeContextPackage,OxenfreeContextText,CONFIG
from plugins.vn_unity_container.oxenfree_additional_bundles import OxenfreeMediumContextPackage,DIALOGUES
from plugins.vn_unity_container.oxenfree_loose import OxenfreeLoosePackage
from scriptneko.sdk import NativePackageContext,Cancellation
from scriptneko.game_library.paths import open_readonly
from .reader import hash_stream,require
from .oxenfree_reflection_roster import STOCK,PROFILE,IMAGE,IMAGE_CFG,IMAGE_START,SCRIPTS,VERSION

WIRE='oxenfree-english-paired-bc6h-v1'
PREFIX='scriptneko-oxenfree-hdr/'
PICTURE=(IMAGE,IMAGE+'.resS')
TRIOS={k:tuple(v['files']) for k,v in GROUPS.items()}
PATHS={PREFIX+Path(v[1]).stem+'.dds':k for k,v in TRIOS.items()}
def groupings(names):
    names=set(names)
    for group in (*TRIOS.values(),PICTURE):
        require(not names.intersection(group) or set(group)<=names,'invalid_outputs')
    require(names<=STOCK.keys() and names.intersection(SCRIPTS),'invalid_outputs')
    return [(path,(path,)) for path in sorted(names.intersection(SCRIPTS))]+(
        [('image',PICTURE)] if IMAGE in names else [])+[(k,v) for k,v in TRIOS.items() if v[0] in names]

def compressed(data):
    import zlib
    return b64encode(zlib.compress(data,9)).decode('ascii')

def binary(value,maximum):
    import zlib
    require(type(value) is str and 0<len(value)<=2*maximum)
    try:
        raw=b64decode(value,validate=True)
        require(b64encode(raw).decode()==value)
        reader=zlib.decompressobj()
        body=reader.decompress(raw,maximum+1)
        require(len(body)==maximum and reader.eof and not reader.unused_data and not reader.unconsumed_tail and any(body))
        return body
    except (ValueError,zlib.error):
        require(False)
def validate(value,validate_standard):
    fields={'schema_version','runtime_version','release_id','branding','locale','profile','plan','files','projection'}
    require(type(value) is dict and set(value)==fields and value['runtime_version']==VERSION)
    profile=value['profile']
    require(type(profile) is dict and (profile.get('profile_id'),profile.get('profile_version'))==PROFILE)
    files=value['files']
    require(type(files) is list and 1<=len(files)<=len(STOCK))
    require(all(type(r) is dict and type(r.get('name')) is str and r['name']==r.get('path') and
                r.get('original')==STOCK.get(r['name']) and r.get('payload') is None for r in files))
    canonical={k:v for k,v in value.items() if k!='projection'}
    canonical['runtime_version']='1.7.0'
    canonical['files']=[dict(r,payload=dict(path=f'payload/{i:04d}.snd',algorithm='sn-block-delta-gzip-v2',
        size=0,sha256='0'*64)) if r['original']!=r.get('output') else r for i,r in enumerate(files)]
    validate_standard(canonical)
    index={r['name']:r for r in files}
    require(len(index)==len(files))
    p=value['projection']
    require(type(p) is dict and set(p)=={'format','edits'} and p['format']==WIRE and type(p['edits']) is dict)
    expected=set()
    for label,paths in groupings(index.keys()):
        changed=[n for n in paths if index[n]['output']!=STOCK[n]]
        if not changed:continue
        require(all(0<index[n]['output']['size']<=256*1024**2 for n in changed))
        expected.add(label)
        entry=p['edits'].get(label)
        if label in SCRIPTS:
            require(type(entry) is dict and 0<len(entry)<=20000 and all(
                type(k) is str and k.isascii() and k.isdecimal() and len(k)<=5 and k==str(int(k)) and
                type(s) is str and 0<len(s.encode())<=262144 and '\0' not in s for k,s in entry.items()))
        elif label=='image':
            require(len(binary(entry,1036800))==1036800)
        else:
            require(len(changed)==3 and len(binary(entry,131232))==131232)
    require(bool(expected) and expected==p['edits'].keys())
    return value

def opened(stack,source,pin,checkpoint):
    with_read=open_readonly(source.parent,source.name,prevent_changes=True,writable_parents=True)
    s=stack.enter_context(with_read)
    require(hash_stream(s,pin['size'],checkpoint)==pin,'source_changed')
    s.seek(0)
    return s

def package(label,cancel):
    if label=='image':return OxenfreeLoosePackage(cancel),IMAGE_CFG
    codec=OxenfreeMediumContextPackage if label in DIALOGUES else OxenfreeContextPackage
    return codec(cancel),CONFIG

def view(codec,src,cfg,ctx):
    idx=codec.inspect(src,cfg,context=ctx)
    require(len(idx.members)==1,'source_changed')
    key=idx.members[0].key
    buf=BytesIO()
    codec.read_member(src,idx,key,buf,cfg,context=ctx)
    return idx,key,buf.getvalue()

def masked(a,b):
    require(len(a)==len(b),'invalid_outputs')
    return (int.from_bytes(a,'little')^int.from_bytes(b,'little')).to_bytes(len(a),'little')

def ordinary(label,src,dst,entry,ctx,cancel,targets=None):
    codec,cfg=package(label,cancel)
    idx,key,raw=view(codec,src,cfg,ctx)
    if targets is not None:
        changed=view(codec,targets,cfg,ctx)[2]
    if label=='image':
        # The exact BC1 object ends in one native image plane after a verified 108-byte prefix.
        require(len(raw)==IMAGE_START+1036800,'source_changed')
        start=IMAGE_START
        end=start+1036800
        if targets is not None:
            require(raw[:start]==changed[:start] and raw[end:]==changed[end:],'output_changed')
            entry=compressed(masked(raw[start:end],changed[start:end]))
        value=raw[:start]+masked(raw[start:end],binary(entry,1036800))+raw[end:]
    else:
        text=OxenfreeContextText()
        before=text.parse(raw,cfg)
        if targets is not None:
            after=text.parse(changed,cfg)
            require(len(before.units)==len(after.units),'output_changed')
            entry={str(i):u.source for i,(old,u) in enumerate(zip(before.units,after.units)) if old.source!=u.source}
        require(type(entry) is dict and all(0<=int(i)<len(before.units) for i in entry),'invalid_outputs')
        value=text.render(before,{before.units[int(i)].key:s for i,s in entry.items()},cfg)
    require(value!=raw and (targets is None or value==changed),'output_changed')
    codec.rebuild(src,idx,{key:BytesIO(value)},dst,cfg,context=ctx)
    return entry

def reflected(label,src,dst,entry,ctx,cancel,upload=None):
    codec=PairedCube(cancel)
    cfg={'scene':label}
    before=codec.export_dds(src,cfg,context=ctx)
    if upload is not None:
        after=upload.read(len(before)+1)
        validate_dds(after)
        entry=compressed(masked(before[len(HEADER):],after[len(HEADER):]))
    revised=HEADER+masked(before[len(HEADER):],binary(entry,131232))
    require(revised!=before,'no_changes')
    validate_dds(revised)
    codec.merge_dds(src,dst,{TRIOS[label][0]:revised},cfg,context=ctx,enabled=True)
    return entry

def project(files,originals,outputs,uploads,locale,room,checkpoint):
    ctx=NativePackageContext('en',locale)
    cancel=Cancellation(lambda:bool(checkpoint and checkpoint()))
    selected={}
    for row in uploads:
        label=PATHS.get(row['path'])
        require(label and label not in selected and row['size']==131380,'invalid_outputs')
        selected[label]=row
    rows={r['name']:r for r in files}
    groups=groupings(rows.keys())
    require(selected.keys()<=dict(groups).keys(),'invalid_outputs')
    edits={}
    for label,names in groups:
        if checkpoint:checkpoint()
        altered=any(rows[n]['output']!=STOCK[n] for n in names)
        if label in TRIOS:require(not altered,'invalid_outputs')
        if not altered and label not in selected:continue
        with TemporaryDirectory(dir=room) as work,ExitStack() as stack:
            source={n:opened(stack,originals[n],STOCK[n],checkpoint) for n in names}
            out={n:stack.enter_context((Path(work)/str(i)).open('x+b')) for i,n in enumerate(names)}
            if label in selected:
                row=selected[label]
                f=opened(stack,row['source'],{k:row[k] for k in ('size','sha256')},checkpoint)
                edits[label]=reflected(label,source,out,None,ctx,cancel,f)
            else:
                target={n:opened(stack,outputs[n],rows[n]['output'],checkpoint) for n in names}
                edits[label]=ordinary(label,source,out,None,ctx,cancel,target)
            for n,f in out.items():
                f.seek(0)
                actual=hash_stream(f,checkpoint=checkpoint)
                if label in selected:rows[n]['output']=actual
                else:require(rows[n]['output']==actual,'output_changed')
    require(edits,'no_changes')
    return dict(format=WIRE,edits=edits)

def apply_projection(root,manifest,backup,on_progress,checkpoint):
    from .install import _apply,_baseline,_safe_read_scope
    ctx=NativePackageContext('en',manifest['locale'])
    cancel=Cancellation(lambda:bool(checkpoint and checkpoint()))
    edits=manifest['projection']['edits']
    index={r['name']:r for r in manifest['files']}
    prepared={}
    with TemporaryDirectory(prefix='sn-oxenfree-reflections-') as name:
        work=Path(name)
        require(disk_usage(work).free>sum(r['output']['size'] for r in index.values())+1024**3,'storage_full')
        with _safe_read_scope(root) as reader:
            for label,names in groupings(index.keys()):
                if checkpoint:checkpoint()
                with ExitStack() as stack:
                    sources={}
                    destinations={}
                    for n in names:
                        path=_baseline(root,manifest,index[n],checkpoint,reader=reader)
                        f=stack.enter_context(reader.open(path))
                        require(hash_stream(f,STOCK[n]['size'],checkpoint)==STOCK[n],'baseline_unavailable')
                        f.seek(0)
                        sources[n]=f
                        if label not in edits:
                            prepared[n]=dict(name=n,path=root/path,**STOCK[n])
                        else:
                            target=work/str(len(prepared))
                            destinations[n]=stack.enter_context(target.open('x+b'))
                            prepared[n]=dict(name=n,path=target,**index[n]['output'])
                    if label not in edits:continue
                    worker=reflected if label in TRIOS else ordinary
                    worker(label,sources,destinations,edits[label],ctx,cancel)
                    for n,f in destinations.items():
                        f.seek(0)
                        pin=index[n]['output']
                        require(hash_stream(f,pin['size'],checkpoint)==pin,'output_mismatch')
                        if on_progress:on_progress(dict(phase='decoding',done=pin['size'],total=pin['size'],file=n,cancellable=True))
        return _apply(root,manifest,[prepared[n] for n in index],True,on_progress,checkpoint)
