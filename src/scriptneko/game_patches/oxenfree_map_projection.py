# SPDX-License-Identifier: GPL-3.0-only
"""Exact authored-text transport for one coordinated OXENFREE Map profile."""

from contextlib import ExitStack
from io import BytesIO
import json
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory

from scriptneko.game_assets.context import NativePackageContext
from scriptneko.game_library.paths import open_readonly

from .oxenfree_map_stock_roster import KEYS, STOCK


VERSION = '1.20.0'
PROFILE = ('profile_oxenfree_map:windows-steam-388880-coordinated-map','1.0.0')
PROVIDER = 'vn_oxenfree_map'
ID = PROVIDER+':coordinated-map'
CONFIG = {'variant':'oxenfree-unity6-coordinated-map-v1'}
DOC = 'map-text.json'
WIRE = 'oxenfree-map-authored-v1'
LIMIT = 32*1024


def manifest_profile(profile):
    return profile['profile_id'],profile['profile_version']


def validate(value, validate_standard):
    from .reader import require

    required = {'schema_version','runtime_version','release_id','branding','locale','profile','plan','files','projection'}
    require(type(value) is dict and set(value)==required and value['runtime_version']==VERSION)
    require(type(value['profile']) is dict and manifest_profile(value['profile'])==PROFILE and
            value['profile']['codecs']==[{'id':ID,'version':'1.0.0'}])
    rows = value['files']
    require(type(rows) is list and len(rows)==len(STOCK) and all(type(row) is dict for row in rows))
    require(all(row.get('name')==row.get('path') and row.get('original')==STOCK.get(row.get('name')) and
                row.get('payload') is None for row in rows))
    require({row['name'] for row in rows}==set(STOCK))
    projection = value['projection']
    require(type(projection) is dict and set(projection)=={'format','translations'} and projection['format']==WIRE)
    edits = projection['translations']
    require(type(edits) is dict and 1<=len(edits)<=len(KEYS) and set(edits)<=set(KEYS) and
            all(type(text) is str and 0<len(text.encode('utf-8'))<=1024 and '\x00' not in text for text in edits.values()) and
            len(json.dumps(projection,ensure_ascii=False).encode('utf-8'))<=LIMIT)
    canonical = {key:item for key,item in value.items() if key!='projection'}
    canonical['runtime_version'] = '1.7.0'
    canonical['files'] = [dict(row,payload={'path':f'payload/{index:04d}.snd','algorithm':'sn-block-delta-gzip-v2',
                                          'size':0,'sha256':'0'*64}) if row['original']!=row['output'] else row
                          for index,row in enumerate(rows)]
    require(any(row['payload'] for row in canonical['files']),'no_changes')
    validate_standard(canonical)
    return value


def open_pinned(source, pin, checkpoint=None):
    from .reader import hash_stream, require

    require(hash_stream(source,pin['size'],checkpoint)==pin,'baseline_unavailable')
    source.seek(0)
    return source


def derive(directory, sources, manifest, native, snapshot, context, *, checkpoint=None, progress=None):
    from .reader import hash_stream, require

    codec = native.format
    before = codec.parse(snapshot.state.document,CONFIG)
    desired = codec.render(before,manifest['projection']['translations'],CONFIG)
    paths = {name:directory/str(index) for index,name in enumerate(sources)}
    with ExitStack() as stack:
        outputs = {name:stack.enter_context(path.open('xb')) for name,path in paths.items()}
        native.rebuild(sources,snapshot,{DOC:BytesIO(desired)},outputs,CONFIG,context=context)
    verified = []
    for row in manifest['files']:
        file = paths[row['name']]
        with file.open('rb') as current:
            evidence = hash_stream(current,row['output']['size'],checkpoint)
        require(evidence==row['output'],'output_mismatch')
        verified.append(dict(name=row['name'],path=file,**evidence))
        if progress:
            progress({'phase':'decoding','done':evidence['size'],'total':evidence['size'],'file':row['path'],
                      'cancellable':True})
    return verified


def native_context(locale, checkpoint):
    from plugins.vn_oxenfree_map.map_coordinated_package import MapPackage
    from scriptneko.sdk import Cancellation

    def cancelled():
        if checkpoint:
            checkpoint()
        return False
    return MapPackage(Cancellation(cancelled)),NativePackageContext('en',locale)


def projection_for(plan, originals, targets, locale, directory, checkpoint, *, native_codec=None):
    from .reader import require

    temp = directory/'derived'
    temp.mkdir()
    native,context = (native_codec,NativePackageContext('en',locale)) if native_codec is not None else native_context(locale,checkpoint)
    with ExitStack() as stack:
        def capture(path,pin):
            require(isinstance(path,Path) and path.is_absolute(),'invalid_outputs')
            stream = stack.enter_context(open_readonly(path.parent,path.name,prevent_changes=True,writable_parents=True))
            return open_pinned(stream,pin,checkpoint)
        current = {row['name']:capture(originals[row['name']],row['original']) for row in plan}
        output = {row['name']:capture(targets[row['name']],row['output']) for row in plan}
        snapshot,after = (native.inspect(files,CONFIG,context=context) for files in (current,output))
        before_doc = native.format.parse(snapshot.state.document,CONFIG)
        after_doc = native.format.parse(after.state.document,CONFIG)
        edits = {new.key:new.source for old,new in zip(before_doc.units,after_doc.units,strict=True) if old.source!=new.source}
        require(bool(edits),'no_changes')
        wire = dict(format=WIRE,translations=edits)
        derive(temp,current,dict(projection=wire,files=plan),native,snapshot,context,checkpoint=checkpoint)
    return wire


def apply_projection(root, manifest, backup, on_progress, checkpoint):
    from .install import _apply, _baseline, _safe_read_scope
    from .reader import require

    native,context = native_context(manifest['locale'],checkpoint)
    budget = 3*1024**3
    with TemporaryDirectory(prefix='sn-oxenfree-map-') as name:
        directory = Path(name)
        require(disk_usage(directory).free>=budget,'storage_full')
        with _safe_read_scope(root) as reader, ExitStack() as inputs:
            sources = {}
            for row in manifest['files']:
                path = _baseline(root,manifest,row,checkpoint,reader=reader)
                handle = inputs.enter_context(reader.open(path))
                sources[row['name']] = open_pinned(handle,row['original'],checkpoint)
            snapshot = native.inspect(sources,CONFIG,context=context)
            prepared = derive(directory,sources,manifest,native,snapshot,context,checkpoint=checkpoint,progress=on_progress)
        return _apply(root,manifest,prepared,backup,on_progress,checkpoint)
