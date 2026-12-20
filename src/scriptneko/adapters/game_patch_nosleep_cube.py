# SPDX-License-Identifier: GPL-3.0-only
"""Prepared stock cubemaps, applied after ordinary images and HDR textures."""
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream
from scriptneko.game_patches.nosleep_cube_sources import STOCK, supports

def require(condition,message,code="invalid"):
    if not condition:
        raise GameAssetError(code,message)

def collect(profile,plan,extras):
    grouped=defaultdict(dict)
    rest=[]
    sources={entry['name']:entry for entry in plan['files']}
    for item in extras:
        path=item['path'].split('/')
        if not (len(path)==4 and path[0]=='scriptneko-hdr' and path[-1].startswith('cube-')):
            rest.append(item)
            continue
        if not supports(profile):
            raise GameAssetError('lineage','The selected project does not accept prepared cubemaps')
        baseline=STOCK.get(path[1])
        require(baseline and path[-1].endswith('.dds'),'Use the captured cubemap DDS path')
        name=baseline['name']
        source=sources.get(name)
        require(source and source['path']==name and source['size']==baseline['size']
                and source['sha256']==baseline['sha256'],'Cubemap bundle not captured')
        address=(path[2],path[3][5:-4])
        key=next(((node,identity) for node,identity,length in baseline['slots']
                  if (node,str(identity))==address and length+148==item['size']),None)
        require(key is not None and key not in grouped[name],'Unknown or duplicate cubemap')
        grouped[name][key]=item
    return grouped,rest

def combine(stock,base,output,edits,check):
    from scriptneko.game_patches.nosleep_cube import Carrier,slots,merge
    _,original,initial=slots(stock,Carrier(),check)
    _,current,surfaces=slots(base,Carrier(),check)
    require(initial==surfaces and edits.keys()<=initial.keys(),'Cubemap layout changed')
    changes={}
    for key,dds in edits.items():
        check()
        before=initial[key].export(original,check)
        require(surfaces[key].export(current,check)==before,'Cubemap already edited','conflict')
        if dds!=before:
            changes[key]=dds
    return merge(base,output,changes,check) if changes else 0

@contextmanager
def prepare(groups,outputs,originals,directory,check,upload_bytes):
    if not groups:
        yield outputs
        return
    selected={row['name']:row for row in outputs}
    require(groups.keys()<=selected.keys() and groups.keys()<=originals.keys(),'Missing captured cubemap')
    limit=768*1024**2
    with TemporaryDirectory(dir=directory,prefix='nosleep-cubes-') as temp:
        for i,(name,entries) in enumerate(sorted(groups.items())):
            check()
            require(sum(r['size'] for r in entries.values())<=192*1024**2,'Cubemap group over budget')
            edits={k:bytes(upload_bytes(v,check)) for k,v in entries.items()}
            row=selected[name]
            original=Path(originals[name])
            current=Path(row['path'])
            result=Path(temp)/f'{i:04d}.bundle'
            table=STOCK[original_name(name)]
            with (open_readonly(original.parent,original.name,prevent_changes=True,writable_parents=True) as stock,
                  open_readonly(current.parent,current.name,prevent_changes=True,writable_parents=True) as base,
                  result.open('x+b') as out):
                for stream,expected in ((stock,table),(base,row)):
                    require(hash_stream(stream,limit,checkpoint=check)=={k:expected[k] for k in ('sha256','size')},
                            'The captured input or native output changed')
                if combine(stock,base,out,edits,check):
                    out.seek(0)
                    selected[name]=dict(row,path=result,**hash_stream(out,limit,checkpoint=check))
        yield [selected[r['name']] for r in outputs]

def original_name(name):
    return name.rsplit('/',1)[1]

