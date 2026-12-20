# SPDX-License-Identifier: GPL-3.0-only
"""Exact stock-bound installer transport for Higurashi Ch.2–4 loose text and PNG."""

from hashlib import sha256
import json

from scriptneko.game_patches import delta, midblock_shrink, midblock_window, short_resize_stock_delta, short_stock_delta
from scriptneko.game_patches.delta_shifted_xor import encode as shifted_xor
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.norco_full_stock_delta import balanced, widths
from scriptneko.game_patches.reader import require
from scriptneko.game_patches.shifted_stock_delta import exact
from scriptneko.sdk import FormatError, GameAssetError, RasterImageCodec


FAMILY = 'profile_higurashi_stock_comments:stock-'
SOURCES = {
    '410890': ('02', 653, 'd0c0d1c95dda2caa3fedb4a209e81ef6a7395c50fbd5a37d256b625575a53028'),
    '472870': ('03', 699, 'c3cef11c4668b40e6210da26e7eb6c02cd454b1e4cff0cc298c58fffdc210756'),
    '526490': ('04', 389, '21ec28fdd4d5c136b46735e457b29aafc5d055a4fa0172a445098232b53b824a'),
}
MENU = {
    '410890': (654, '248793ecddffde932de90c794ca54dc69aa40567bd1e44ae7ccc0c2a8b8f5b60'),
    '472870': (700, '754bb9d7be17f13d6d629264cd3f726edffb4929142524bb7eab2e06c183e1d6'),
}
MAX_OUTPUT = 8 * 2**20
SMALL_CODECS = {codec.ALGORITHM:codec for codec in
                (short_stock_delta, short_resize_stock_delta, midblock_shrink, midblock_window)}


def identity(profile, enabled_apps):
    if not isinstance(profile.get('profile_id'),str):
        return None
    name = profile['profile_id']
    if not name.startswith(FAMILY):
        return None
    scope = name[len(FAMILY):].split('-',2)
    if len(scope) != 3:
        return None
    app, locale, edition = scope
    if app not in enabled_apps or app not in SOURCES or locale not in ('en','ja'):
        return None
    episode, count, roster = SOURCES[app]
    if edition == 'compiled-menu-v2' and locale == 'en' and app in MENU and profile.get('version') == '1.1.0':
        count, roster = MENU[app]
    elif edition != 'compiled-v1' or profile.get('version') != '1.0.0':
        return None
    require(profile.get('source_locales') == [locale], 'invalid_profile')
    return app,locale,episode,count,roster


def lane(scope,name):
    root=f'HigurashiEp{scope[2]}_Data/'
    if scope[0] in MENU and scope[3] == MENU[scope[0]][0] and name == root+'sharedassets0.assets':
        return 'text-refresher'
    prefix=root+'StreamingAssets/'
    if name.startswith(prefix+'CompiledScripts/') and name.endswith('.mg'):
        return 'script'
    if name.startswith(prefix) and name.endswith('.png'):
        return 'png'
    return None


def algorithm(scope,name,original,target):
    if original==target:
        return delta.ALGORITHM
    kind=lane(scope,name)
    require(kind is not None, 'invalid_outputs')
    before, after = original['size'],target['size']
    if kind=='text-refresher':
        require(before < after <= before + 64 * 1024, 'invalid_outputs')
        return delta.ALGORITHM
    require(0<before<=MAX_OUTPUT and 0<after<=MAX_OUTPUT,'invalid_outputs')
    if before==after<delta.BLOCK:
        return short_stock_delta.ALGORITHM
    for codec in (short_resize_stock_delta,midblock_shrink,midblock_window):
        if codec.valid_sizes(before,after):
            return codec.ALGORITHM
    widths(before,after)
    return delta.ALGORITHM


def selected(profile,plan,outputs,*,enabled_apps):
    scope=identity(profile,enabled_apps)
    if scope is None:
        return None, frozenset()
    rows=plan['files']
    require(len(rows)==len(outputs)==scope[3], 'invalid_outputs')
    require(all(row['name']==row['path'] for row in rows) and len({row['name'] for row in rows})==scope[3], 'invalid_outputs')
    roster=sorted((row['name'],row['size'],row['sha256']) for row in rows)
    packed=json.dumps(roster,separators=(',',':'),ensure_ascii=True).encode()
    require(sha256(packed).hexdigest()==scope[4], 'source_changed')
    required=set()
    for name,size,pin in roster:
        original={'size':size,'sha256':pin}
        result={key:outputs[name][key] for key in original}
        if original!=result and lane(scope,name):
            required.add(algorithm(scope,name,original,result))
    return scope, frozenset(required)


def validate_script(scope,old,new):
    from plugins.vn_higurashi_stock_comments.adapter import native_config
    from plugins.vn_mgscript.compiled import MGScriptCompiled

    app,locale=scope[:2]
    model=MGScriptCompiled()
    active=native_config(app,locale)
    before,after=(model.parse(raw,active) for raw in (old,new))
    require({unit.key for unit in before.units}=={unit.key for unit in after.units},'output_changed')
    revised={row.key:row.source for row in after.units}
    changes={row.key:revised[row.key] for row in before.units if row.source!=revised[row.key]}
    require(changes and model.render(before,changes,active)==new,'output_changed')
    opposite=native_config(app,'ja' if locale=='en' else 'en')
    require(model.parse(old,opposite).units==model.parse(new,opposite).units,'output_changed')


def validate_png(old,new):
    raster=RasterImageCodec('resource_loose_raster:raster')
    config={'format':'png'}
    before,after=(raster.decode(raw,config) for raw in (old,new))
    require(raster.encode(before,{frame.frame_id:frame.png for frame in after.frames},config)==new,'output_changed')


def write_refresher(scope,item,original,target,destination,checkpoint):
    from plugins.vn_higurashi_earlier_scene_labels.labels import EDITIONS, LegacyLabelsArchive

    app, locale = scope[:2]
    edition=EDITIONS[app]
    require(item['original']=={'size':edition.size,'sha256':edition.native_sha256},'source_changed')
    codec=LegacyLabelsArchive()
    config={'edition':app,'language':locale}
    old,new=(codec.inspect(source,config).state.state for source in (original,target))
    expected=item['output']
    require(old.source_sha256==edition.native_sha256 and old.size==edition.size,'source_changed')
    require(new.source_sha256==expected['sha256'] and new.size==expected['size'],'output_changed')
    # The native derivative inspector has matched the pinned prefix and all
    # bytes in this stock body. The authorized locale's new labels are appended.
    offset=edition.data_offset
    result=shifted_xor(original,target,destination,old.size,new.size,[(offset,offset,old.size-offset)],checkpoint)
    require(result['literal_bytes']==0 and result['original_sha256']==edition.native_sha256
            and result['output_sha256']==expected['sha256'],'output_changed')
    return result


def write(scope,item,original,target,destination,checkpoint):
    name, file_path = item['name'],item['path']
    expected, resulting = item['original'],item['output']
    chosen=algorithm(scope,name,expected,resulting)
    require(name==file_path and chosen==item['payload']['algorithm'] and expected!=resulting,'invalid_outputs')
    checkpoint()
    kind=lane(scope,name)
    if kind=='text-refresher':
        try:
            return write_refresher(scope,item,original,target,destination,checkpoint)
        except (FormatError,GameAssetError) as error:
            raise PatchError('output_changed') from error
    count,wanted=expected['size'],resulting['size']
    require(original.seek(0,2)==count,'source_changed')
    require(target.seek(0,2)==wanted,'output_changed')
    old,new=exact(original,0,count),exact(target,0,wanted)
    actual,output_hash=sha256(old).hexdigest(),sha256(new).hexdigest()
    require(actual==expected['sha256'],'source_changed')
    require(output_hash==resulting['sha256'],'output_changed')
    try:
        if kind=='script':
            validate_script(scope,old,new)
        else:
            validate_png(old,new)
    except (FormatError,GameAssetError) as error:
        raise PatchError('output_changed') from error
    if chosen==delta.ALGORITHM:
        result=balanced(original,target,destination,count,wanted,checkpoint)
        require(result['literal_bytes']==0 and result['original_sha256']==actual and result['output_sha256']==output_hash,
                'output_changed')
        return result
    encoded=SMALL_CODECS[chosen].encode(old,new)
    require(destination.write(encoded)==len(encoded),'output_changed')
    return {'original_sha256':actual,'output_sha256':output_hash,
            'stock_copy_bytes':0,'stock_xor_bytes':wanted,'literal_bytes':0}
