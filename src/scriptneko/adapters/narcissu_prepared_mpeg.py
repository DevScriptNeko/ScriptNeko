# SPDX-License-Identifier: GPL-3.0-only
"""Private admission and stock-only build hooks for the Narcissu final-I artwork."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_cinderella_compact import checked_copy
from scriptneko.adapters.game_patch_tokyo_babel_mpeg import trace, trusted_tools
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import hash_stream

from . import narcissu_compact_story_raster as compact
from .narcissu_prepared_final_slice import DONOR_LIMIT, FRAME, LENGTH, PIN, assemble, write_stock_delta


PROFILE=('profile_narcissu_prepared_mpeg:steam-en-named-final-mpeg-i', '1.0.0')
COMPACT=('profile_narcissu_prepared_mpeg:steam-en-named-final-mpeg-i-compact', '1.1.0')
FOLDER='scriptneko-narcissu'
UPLOAD=FOLDER+'/final-picture.m1v'
MOVIE='nar01.mpg'
EXPECTED={'size':LENGTH,'sha256':PIN}


def require(value, message, code='invalid'):
    if not value:
        raise GameAssetError(code,message)


def matches(profile):
    return (profile.get('profile_id'),profile.get('version')) in (PROFILE,COMPACT)


def select(plan,extras,profile_lookup):
    targeted=[row for row in extras if row['path'].partition('/')[0].casefold()==FOLDER]
    raw=any(row['path'].casefold()==MOVIE for row in extras)
    if not targeted and not raw:
        return None
    profile=profile_lookup()
    if matches(profile):
        require(not raw,'Use the addressed Narcissu final-picture donor','conflict')
    if not targeted:
        return None
    require(matches(profile),'Select the exact Narcissu prepared MPEG recipe','lineage')
    require(len(targeted)==1 and targeted[0]['path']==UPLOAD,'Choose one elementary MPEG-1 picture')
    upload,=targeted
    require(20<upload['size']<=DONOR_LIMIT,'The Narcissu donor exceeds its upload budget','limit')
    candidates=[row for row in plan['files'] if row['path'].casefold()==MOVIE or row['name']==MOVIE]
    declared=[row for row in profile['sources'] if row['name']==MOVIE]
    require(len(candidates)==len(declared)==1 and candidates[0]['path']==candidates[0]['name']==MOVIE
            and all(candidates[0].get(key)==value for key,value in EXPECTED.items())
            and declared[0].get('sha256')==PIN
            and declared[0]['archive']['codec_id']=='resource_loose_raster:single-file',
            'Capture the exact stock Narcissu movie in the optional recipe','lineage')
    return upload


def decoded(tool,path,out,check):
    args=('-v','error','-nostdin','-err_detect','explode','-xerror','-protocol_whitelist','file',
          '-f','mpeg','-threads','2','-copyts','-i',path,'-map','0:v:0','-an',
          '-fps_mode','passthrough','-enc_time_base:v','demux','-threads:v','1','-c:v','rawvideo',
          '-f','framehash','-hash','sha256','-')
    raw=trace(tool,args,out,check,maximum=1024**2)
    require(b'#tb 0: 1/90000' in raw and b'#dimensions 0: 800x600' in raw,
            'Decoded Narcissu geometry or sample clock differs')
    rows=[tuple(cell.strip() for cell in line.split(b',')) for line in raw.splitlines() if not line.startswith(b'#')]
    require(len(rows)==4765 and all(len(row)==6 and row[0]==b'0' and row[4]==b'720000'
            and len(row[5])==64 for row in rows),'Invalid native decoded Narcissu frame table')
    return rows


def compact_profile(profile):
    return (profile.get('profile_id'),profile.get('version'))==COMPACT


def compact_outputs(profile,outputs,originals,room,check):
    if not compact_profile(profile):
        return outputs
    result=[]
    for row in outputs:
        name=row['name']
        original=Path(originals[name])
        if name not in compact.PINS:
            if name!=MOVIE:
                with open_readonly(original.parent,original.name,prevent_changes=True,writable_parents=True) as stock:
                    facts=hash_stream(stock,row['size'],check)
                require(all(row[key]==facts[key] for key in ('size','sha256')),
                        'Only the exact source text, archived BMP and prepared movie can change','conflict')
            result.append(row)
            continue
        pin,size=compact.PINS[name]
        if row['sha256']==pin and row['size']==size:
            result.append(row)
            continue
        limit=size+(2*1024**2 if name==compact.ARC else 0)
        require(0<row['size']<=limit,'The compact native carrier exceeds its original data budget','limit')
        with open_readonly(original.parent,original.name,prevent_changes=True,writable_parents=True) as stock:
            baseline=stock.read(size+1)
        with Path(row['path']).open('rb') as produced:
            output=produced.read(limit+1)
        require(len(output)==row['size'],'A compact native export changed while opening','output_changed')
        check()
        try:
            if name==compact.SCRIPT:
                source,=[value for value in profile['sources'] if value['name']==name]
                rule,=[value for value in source['rules'] if value['kind']=='dialogue']
                native,copies=compact.fixed_script(baseline,output,rule['codec']['config'])
            else:
                native,copies=compact.fixed_archive(baseline,output)
        except ValueError as error:
            raise GameAssetError('invalid',str(error)) from error
        target=room/name
        target.write_bytes(native)
        with target.open('rb') as verified:
            facts=hash_stream(verified,size,check)
        result.append({**row,**facts,'path':target,'narcissu_compact_stock_copies':copies})
    return result


@contextmanager
def after(previous,profile,plan,originals,scratch,check):
    with previous as (outputs,extras):
        upload=select(plan,extras,lambda:profile)
        if upload is None:
            if compact_profile(profile):
                with TemporaryDirectory(dir=scratch,prefix='sn-narcissu-compact-') as folder:
                    yield compact_outputs(profile,outputs,originals,Path(folder),check),extras
            else:
                yield outputs,extras
            return
        prior,=[row for row in outputs if row['name']==MOVIE]
        require(all(prior.get(key)==value for key,value in EXPECTED.items()),
                'Original movie conflicts with a prepared native export','conflict')
        with TemporaryDirectory(dir=scratch,prefix='sn-narcissu-prepared-') as folder, trusted_tools(check) as tools:
            room=Path(folder)
            donor=room/'donor.m1v'
            revised=room/'revised.mpg'
            stock=Path(originals[MOVIE])
            checked_copy(upload['source'],donor,{key:upload[key] for key in ('sha256','size')},DONOR_LIMIT,
                         check,code='upload_changed')
            with open_readonly(stock.parent,stock.name,prevent_changes=True,writable_parents=True) as source:
                check()
                try:
                    movie,copies=assemble(source.read(LENGTH+1),donor.read_bytes())
                except ValueError as error:
                    raise GameAssetError('invalid',str(error)) from error
                check()
                revised.write_bytes(movie)
                del movie
                before=decoded(tools[0],stock,room/'stock.frames',check)
                target=decoded(tools[0],revised,room/'revised.frames',check)
                require(before[:FRAME]==target[:FRAME] and before[FRAME]!=target[FRAME]
                        and all(old[:-1]==new[:-1] for old,new in zip(before,target,strict=True)),
                        'Prepared Narcissu picture changed an unapproved frame or clock')
            with revised.open('rb') as result:
                proof=hash_stream(result,LENGTH,check)
            item={**prior,**proof,'path':revised,'narcissu_final_stock_copies':copies}
            complete=[item if row is prior else row for row in outputs]
            yield compact_outputs(profile,complete,originals,room,check), [row for row in extras if row is not upload]


def applies(profile,item):
    return matches(profile) and item['name']==item['path']==MOVIE


def compact_applies(profile,item):
    return compact_profile(profile) and item['name']==item['path'] and item['name'] in compact.PINS


def write_compact(item,original,target,output,copies,check):
    name=item['name']
    pin,size=compact.PINS[name]
    if item['original']!={'sha256':pin,'size':size} or item['output']['size']!=size or not copies:
        raise PatchError('invalid_outputs')
    result=compact.write(name,original,target,output,copies,check)
    if result['output_sha256']!=item['output']['sha256']:
        raise PatchError('output_changed')
    return result


def write(item,original,target,output,copies,check):
    if item['original']!=EXPECTED or item['output']['size']!=LENGTH or not copies:
        raise PatchError('invalid_outputs')
    result=write_stock_delta(original,target,output,copies,checkpoint=check)
    if result['output_sha256']!=item['output']['sha256']:
        raise PatchError('output_changed')
    return result
