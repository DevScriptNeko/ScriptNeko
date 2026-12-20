# SPDX-License-Identifier: GPL-3.0-only
"""Admit and stage only captured exact Highway Blossoms prepared boot videos."""

from contextlib import contextmanager
from os import environ
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory

from scriptneko.game_assets.profile_ids import canonical_profile_id
from scriptneko.adapters.game_patch_cinderella_compact import checked_copy
from scriptneko.adapters.game_patch_starnova_guard import capture
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from .highway_boot_guard import CATALOG,CODEC_ID,MAX_MEDIA,MEDIA_PREFIX,PREFIX,verify
from ..game_patches.highway_composed_stock import FIELD as COMPOSED_FIELD, selected as composed_profile


TOOL_ENV='SCRIPTNEKO_HIGHWAY_TRUSTED_FFMPEG'
TOOL_PIN='1a65d5b0b10d8d9a81d2824a3538046a40ed3607c906b335a166add87613f705'
STOCK={MEDIA_PREFIX+name:{'size':fact.stock_bytes,'sha256':fact.digest} for name,fact in CATALOG.items()}


def need(condition,message,code='invalid'):
    if not condition:
        raise GameAssetError(code,message)


def selections(plan,rows,profile=None):
    result={}
    for row in rows:
        path=row['path']
        if path.startswith(MEDIA_PREFIX) and path.removeprefix(MEDIA_PREFIX) in CATALOG:
            # The existing private 1.12 compatibility remains available; the
            # guarded successor cannot shadow a captured native source.
            need(profile is None or ((canonical_profile_id(profile['profile_id']),profile['version']) != CODEC_ID and not composed_profile(profile)),
                 'Use the Highway prepared boot namespace for these native sources','conflict')
        if not path.casefold().startswith(PREFIX):
            continue
        filename=path.removeprefix(PREFIX)
        need(filename in CATALOG and filename not in result,'Select a unique qualified Highway boot variant')
        size=row['size']
        need(type(size) is int and CATALOG[filename].stock_bytes <= size <= MAX_MEDIA,
             'Prepared Highway boot file is outside its verified stock size bounds','limit')
        result[filename]=row
    if result:
        if profile is not None:
            need((canonical_profile_id(profile['profile_id']),profile['version']) == CODEC_ID or composed_profile(profile),
                 'Use the exact English Highway prepared boot profile','lineage')
        pins={row['name']:{'size':row['size'],'sha256':row['sha256']} for row in plan['files']
              if row['name']==row['path']}
        need(all(pins.get(MEDIA_PREFIX+name)==STOCK[MEDIA_PREFIX+name] for name in result),
             'Capture the exact corresponding Highway boot originals','lineage')
    return result


@contextmanager
def decoder(check):
    path=Path(environ.get(TOOL_ENV,''))
    need(path.is_absolute() and path.name.casefold()=='ffmpeg.exe',
         'Configure the pinned local Highway movie decoder','decoder_unavailable')
    try:
        with open_readonly(path.parent,path.name,prevent_changes=True) as opened:
            observed=hash_stream(opened,128*1024**2,check)
            need(observed['sha256']==TOOL_PIN,'Highway movie decoder fingerprint differs','decoder_unavailable')
            yield path
    except OSError as exc:
        raise GameAssetError('decoder_unavailable','Cannot lease the pinned Highway movie decoder') from exc


def frames(path,room,tool,fact,check):
    arguments=('-nostdin','-v','error','-xerror','-err_detect','explode','-copyts',
        '-protocol_whitelist','file','-f','matroska','-threads','4','-i',path,
        '-map','0:v:0','-fps_mode','passthrough','-enc_time_base:v','1/1000',
        '-c:v','rawvideo','-threads:v','1','-f','framehash','-hash','sha256','-')
    out=capture(tool,arguments,room,check,seconds=180,maximum=512*1024)
    need(b'#tb 0: 1/1000' in out,'Unexpected Highway boot decoded clock')
    rows=tuple(tuple(x.strip() for x in line.split(b',')) for line in out.splitlines() if not line.startswith(b'#'))
    expected=str(fact.width*fact.height*3//2).encode()
    need(len(rows)==fact.count and all(len(row)==6 and row[0]==b'0' and row[4]==expected and len(row[-1])==64 for row in rows),
         'Unexpected Highway boot decoded frame geometry or count')
    return rows


def verify_decoded(stock,target,room,tool,fact,check):
    before=frames(stock,room,tool,fact,check)
    after=frames(target,room,tool,fact,check)
    need(all(a[:-1]==b[:-1] for a,b in zip(before,after,strict=True)),'Highway boot decoded clock differs')
    changed=[i for i,(a,b) in enumerate(zip(before,after,strict=True)) if a[-1]!=b[-1]]
    need(bool(changed) and all(fact.start<=i<fact.stop for i in changed),
         'Highway boot pixels changed outside the verified GOP')
    capture(tool,('-nostdin','-v','error','-xerror','-err_detect','explode','-protocol_whitelist','file',
        '-f','matroska','-i',target,'-map','0:a:0','-map','0:a:1','-f','null','-'),room,check,seconds=25,maximum=1024)


@contextmanager
def prepare(profile,plan,outputs,originals,extras,scratch,check):
    edits=selections(plan,extras,profile)
    if not edits:
        yield outputs,extras
        return
    before={row['name']:row for row in outputs}
    need(all(MEDIA_PREFIX+name in before and MEDIA_PREFIX+name in originals for name in edits),
         'Prepared Highway boot movies require their native export slots','lineage')
    need(disk_usage(scratch).free > 2*sum(row['size'] for row in edits.values())+MAX_MEDIA,
         'Insufficient local space for prepared Highway boot validation','disk_space')
    with TemporaryDirectory(dir=scratch,prefix='sn-highway-boot-issuer-') as tmp, decoder(check) as tool:
        root=Path(tmp)
        replacements={}
        for name,extra in edits.items():
            check()
            path=MEDIA_PREFIX+name
            row,fact=before[path],CATALOG[name]
            need({key:row[key] for key in ('sha256','size')}==STOCK[path],
                 'Prepared Highway boot conflicts with another native output','conflict')
            stock=root/('stock-'+name)
            target=root/('prepared-'+name)
            checked_copy(originals[path],stock,STOCK[path],MAX_MEDIA,check,code='source_changed')
            evidence={key:extra[key] for key in ('sha256','size')}
            checked_copy(extra['source'],target,evidence,MAX_MEDIA,check,code='upload_changed')
            try:
                ranges,_,_=verify(stock.read_bytes(),target.read_bytes(),fact,check)
            except (ValueError,OverflowError,TypeError) as exc:
                if isinstance(exc,GameAssetError):
                    raise
                raise GameAssetError('invalid','Prepared Highway boot replacement changed protected media data') from exc
            verify_decoded(stock,target,root,tool,fact,check)
            field=COMPOSED_FIELD if composed_profile(profile) else 'stock_exact_extents'
            replacements[path]=dict(row,path=target,**{field:ranges},**evidence)
        consumed={PREFIX+name for name in edits}
        yield [replacements.get(row['name'],row) for row in outputs],[
            row for row in extras if row['path'] not in consumed]


@contextmanager
def prepare_before(other,runtime,profile,plan,outputs,originals,extras,scratch,check):
    """Keep the existing outer context manager budget in the release worker."""
    with prepare(profile,plan,outputs,originals,extras,scratch,check) as (result,pending):
        with other(runtime,plan,result,originals,pending,scratch,check) as prepared:
            yield prepared
