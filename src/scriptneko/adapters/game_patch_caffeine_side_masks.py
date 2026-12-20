# SPDX-License-Identifier: GPL-3.0-only
"""Admit only the 410 exact Caffeine 1.7 prepared side-mask destinations."""

from contextlib import ExitStack, contextmanager
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory

from scriptneko.game_assets.profile_ids import canonical_profile_id
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from .game_patch_cinderella_compact import checked_copy
from .game_patch_caffeine_side_mask_guard import MAX_PREPARED_BYTES, SideMaskError, SourceSpec, verify
from .game_patch_sona_media import capture, require, trusted_tools


PROFILE = ('profile_caffeine_victorias_legacy_graphics:windows-base-declared-side-mask-films','1.7.0')
PROFILES = frozenset({PROFILE, ('profile_caffeine_victorias_legacy_graphics:windows-base-shell-and-source-speakers', '1.8.0'), ('profile_caffeine_victorias_legacy_graphics:windows-base-opaque-prepared-webm', '1.9.0'), ('profile_caffeine_victorias_legacy_graphics:windows-base-expanded-opaque-vp8', '1.10.0'), ('profile_caffeine_victorias_legacy_graphics:windows-base-opaque-vp8-final-pictures', '1.11.0'), ('profile_caffeine_victorias_legacy_graphics:windows-base-verified-route-speakers', '1.12.0'), ('profile_caffeine_victorias_legacy_graphics:windows-base-kikai-wordmark', '1.13.0')})
PREFIX = 'scriptneko-caffeine-side-mask'
CATALOGUE_PIN = 'f0b55402737991289a1b5a9a855f40770367ade6c0a7ab46454ba39c84c5c117'
CATALOGUE_FILE = 'caffeine_side_mask_routes.json'
RPA_LIMIT = 16*1024**3


def is_prepared_path(path):
    return path.split('/',1)[0].casefold()==PREFIX


@lru_cache(maxsize=1)
def catalogue():
    path = Path(__file__).with_name(CATALOGUE_FILE)
    with path.open('rb') as stream:
        data = stream.read(128*1024+1)
    require(len(data)<=128*1024 and sha256(data).hexdigest()==CATALOGUE_PIN,'Caffeine prepared-side-mask catalogue differs','lineage')
    rows = json.loads(data)
    require(type(rows) is dict and len(rows)==410,'Unexpected Caffeine prepared-side-mask catalogue','lineage')
    return {name:(size,SourceSpec(pin,w,h,frames,sound)) for name,(size,pin,w,h,frames,sound) in rows.items()}


def chosen_files(base,plan,extras,*,profile=None,profile_lookup=None):
    rows = tuple(row for row in extras if is_prepared_path(row['path']))
    if not rows:
        return {}
    if profile is None:
        require(profile_lookup is not None,'Select the exact Caffeine 1.7 media recipe','lineage')
        profile = profile_lookup()
    require((canonical_profile_id(profile.get('profile_id')),profile.get('version')) in PROFILES,'Select the exact compatible Caffeine media recipe','lineage')
    pins = {entry['name']:(entry['size'],entry['sha256']) for entry in plan['files'] if entry['name']==entry['path']}
    require(pins.get(base.ARCHIVE)==(base.ARCHIVE_SIZE,base.ARCHIVE_PIN)
            and pins.get('game/scripts.rpa',(None,None))[1]==base.SCRIPT_PIN,
            'The side-mask films require the exact selected Caffeine video and script archives','lineage')
    allowed = catalogue()
    selected = {}
    for row in rows:
        prefix,separator,name = row['path'].partition('/')
        require(prefix==PREFIX and separator and name in allowed and name not in selected,
                'Select a prepared path declared by the captured Caffeine scripts','conflict')
        require(0<row['size']<=MAX_PREPARED_BYTES,'Prepared Caffeine side-mask video exceeds its byte limit','limit')
        selected[name] = row
    return selected


def capture_exact(codec,source,index,declared,config,room,check):
    captured = {}
    table = catalogue()
    for ordinal,entry in enumerate(index.members):
        if entry.name not in declared:
            continue
        size,spec = table[entry.name]
        require(entry.size==size,'Original Caffeine side-mask member size differs','source_changed')
        path = room/f'mask-stock-{ordinal}.webm'
        with path.open('xb') as output:
            codec.read_member(source,index,entry.key,output,config)
        with path.open('rb') as original:
            require(hash_stream(original,size,check)=={'size':size,'sha256':spec.sha256},
                    'Original Caffeine side-mask member bytes differ','source_changed')
        captured[entry.name] = path,entry.key,spec
    require(set(captured)==set(declared),'A pinned Caffeine side-mask movie is unavailable','lineage')
    return captured


@contextmanager
def prepare(base,runtime,profile,plan,outputs,originals,extras,scratch,check):
    require((canonical_profile_id(profile.get('profile_id')),profile.get('version')) in PROFILES,'Select the exact compatible Caffeine media recipe','lineage')
    prepared = chosen_files(base,plan,extras,profile=profile)
    legacy = base.legacy_chosen_files(plan,extras)
    require(prepared.keys().isdisjoint(legacy),'Two prepared uploads target the same Caffeine movie','conflict')
    if not (prepared or legacy):
        yield outputs,extras
        return
    banks = [row for row in outputs if row['name']==base.ARCHIVE]
    require(len(banks)==1 and (banks[0]['size'],banks[0]['sha256'])==(base.ARCHIVE_SIZE,base.ARCHIVE_PIN),
            'The captured Caffeine video archive differs','lineage')
    all_payloads = tuple(prepared.values())+tuple(legacy.values())
    extent = base.ARCHIVE_SIZE+sum(row['size'] for row in all_payloads)
    require(extent<=RPA_LIMIT,'Prepared Caffeine movies exceed the native archive size','limit')
    require(disk_usage(scratch).free>=extent+sum(row['size'] for row in all_payloads),
            'Insufficient space for Caffeine film validation and rebuilding','limit')
    stock = Path(originals[base.ARCHIVE])
    with TemporaryDirectory(dir=scratch,prefix='sn-caffeine-v17-media-') as folder,ExitStack() as stack:
        room = Path(folder)
        decoder,probe = stack.enter_context(trusted_tools(check))
        provider = stack.enter_context(runtime.plugins.operation('vn_renpy_container',invocation=_scope()))
        codec = provider.archive_codecs[base.ENTRY]
        source = stack.enter_context(open_readonly(stock.parent,stock.name,prevent_changes=True,writable_parents=True))
        require(hash_stream(source,base.ARCHIVE_SIZE,check)=={'size':base.ARCHIVE_SIZE,'sha256':base.ARCHIVE_PIN},
                'Original Caffeine video archive differs','source_changed')
        source.seek(0)
        index = codec.inspect(source,base.CFG)
        require(len(index.members)==598,'Caffeine native movie index differs')
        preserved = set(legacy)|({base.MASK} if base.COLOR in legacy else set())
        before = base.extract(codec,source,index,preserved,room,check)
        masks = capture_exact(codec,source,index,prepared,base.CFG,room,check)
        replacements = {}
        for ordinal,(name,row) in enumerate(legacy.items()):
            native,key = before[name]
            path = room/f'legacy-edit-{ordinal}.webm'
            checked_copy(row['source'],path,{field:row[field] for field in ('size','sha256')},base.MAX_UPLOAD,check,code='upload_changed')
            if name==base.MEMBER:
                path=base.remux(native,base.donor_packet(path.read_bytes()),room,check,decoder,probe)
            else:
                base.prepared_visual(name,native,path,decoder,probe,room,check)
            replacements[key]=stack.enter_context(path.open('rb'))
        for ordinal,(name,row) in enumerate(prepared.items()):
            native,key,spec = masks[name]
            path = room/f'prepared-side-mask-{ordinal}.webm'
            checked_copy(row['source'],path,{field:row[field] for field in ('size','sha256')},MAX_PREPARED_BYTES,check,code='upload_changed')
            try:
                verify(native,path,spec,decoder=decoder,probe=probe,room=room,capture=capture,check=check)
            except SideMaskError as error:
                require(False,str(error),'invalid')
            replacements[key] = stack.enter_context(path.open('rb'))
        rebuilt = room/'video.rpa'
        with rebuilt.open('xb') as output:
            codec.rebuild(source,index,replacements,output,base.CFG)
        with rebuilt.open('rb') as output:
            fresh = codec.inspect(output,base.CFG)
            require([(one.key,one.name) for one in fresh.members]==[(one.key,one.name) for one in index.members],
                    'Caffeine rebuilt native archive index changed')
            output.seek(0)
            evidence = hash_stream(output,RPA_LIMIT,check)
        consumed = {id(row) for row in all_payloads}
        yield ([dict(row,path=rebuilt,**evidence) if row['name']==base.ARCHIVE else row for row in outputs],
               [row for row in extras if id(row) not in consumed])
