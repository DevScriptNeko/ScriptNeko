# SPDX-License-Identifier: GPL-3.0-only
"""Stock-bound binary transport for the exact VA11 atlas archive."""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryFile
import json

from scriptneko.game_patches import delta, midblock_shrink, midblock_window, short_resize_stock_delta, short_stock_delta
from scriptneko.game_patches.norco_full_stock_delta import balanced, widths
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.shifted_stock_delta import encode, exact
from scriptneko.sdk import FormatError, GameAssetError, RasterImageCodec

IDENTITY=('profile_va11_en:windows-steam-447530-en-atlases-and-update-scripts','1.1.0')
NATIVE='data.win'
IMAGE='vn_gamemaker:va11-native-png'
PNG={'format':'png'}
ORIGINAL={'size':221895676,'sha256':'f14c4443838179f633f362c6fa20ca849d479c555eb315a507b4165ffa940991'}
SCOPE_SHA='4643381a4adcf407eda0123c341950e165828355dbaa664c4953b306678557e0'
SHORT_TRANSPORT={codec.ALGORITHM:codec for codec in
                 (short_stock_delta,short_resize_stock_delta,midblock_window,midblock_shrink)}


def require(condition):
    if not condition:
        raise PatchError('invalid_outputs')


def stock_scope():
    raw=Path(__file__).with_name('va11_stock_scope.json').read_bytes()
    require(sha256(raw).hexdigest()==SCOPE_SHA)
    return json.loads(raw)


def selected(profile,plan):
    if (profile.get('profile_id'),profile.get('version'))!=IDENTITY:
        return False
    baseline=stock_scope()
    rows=plan['files']
    require(len(rows)==len(baseline) and all(row['name']==row['path'] for row in rows)
            and {row['name']:{key:row[key] for key in ('size','sha256')} for row in rows}==baseline)
    return True


def algorithm(name,path,original,after):
    require(name==path and stock_scope().get(name)==original)
    if original==after:
        return delta.ALGORITHM
    before,target=original['size'],after['size']
    if name==NATIVE:
        require(before>=delta.BLOCK and target>=delta.BLOCK)
        return delta.ALGORITHM
    if 0<before==target<delta.BLOCK:
        return short_stock_delta.ALGORITHM
    for codec in (short_resize_stock_delta,midblock_shrink,midblock_window):
        if codec.valid_sizes(before,target):
            return codec.ALGORITHM
    widths(before,target)
    return delta.ALGORITHM


def dialects(profile,plan,outputs):
    if not selected(profile,plan):
        return set()
    return {algorithm(row['name'],row['path'],{key:row[key] for key in ('size','sha256')},
                      {key:outputs[row['name']][key] for key in ('size','sha256')}) for row in plan['files']}


def pages(codec,stream,index,keys):
    from plugins.vn_gamemaker.native_atlas_archive import CONFIG

    result={}

    @contextmanager
    def output(key):
        capture=BytesIO()
        yield capture
        result[key]=capture.getvalue()

    codec.read_members(stream,index,keys,output,CONFIG)
    return result


def same(first,second):
    first.seek(0)
    second.seek(0)
    while True:
        left=first.read(1024*1024)
        require(left==second.read(1024*1024))
        if not left:
            break


def validated_copies(original,target):
    from plugins.vn_gamemaker.native_atlas_archive import CONFIG, Va11TexturePages

    archive=Va11TexturePages()
    initial,final=(archive.inspect(stream,CONFIG) for stream in (original,target))
    initial_pages={member.key:item for member,item in zip(initial.members,initial.state.payloads,strict=True)}
    final_pages={member.key:item for member,item in zip(final.members,final.state.payloads,strict=True)}
    require(initial_pages.keys()==final_pages.keys())
    changed=tuple(key for key in initial_pages if initial_pages[key][2]!=final_pages[key][2])
    require(bool(changed))
    stock=pages(archive,original,initial,changed)
    exported=pages(archive,target,final,changed)
    raster=RasterImageCodec(IMAGE)
    replacements={}
    for key in changed:
        before=raster.decode(stock[key],PNG)
        after=raster.decode(exported[key],PNG)
        tiles={tile.frame_id:tile.png for tile in after.frames}
        require(raster.encode(before,tiles,PNG)==exported[key])
        replacements[key]=BytesIO(exported[key])
    with TemporaryFile() as computed:
        archive.rebuild(original,initial,replacements,computed,CONFIG)
        same(computed,target)

    header=initial.state.texture_start-8
    require(header==final.state.texture_start-8)
    copies=[(8,8,header-8)]
    for key in initial_pages.keys()-set(changed):
        before,after=initial_pages[key],final_pages[key]
        require(before[1:]==after[1:])
        copies.append((before[0],after[0],before[1]))
    stock_audio=initial.state.audio_addresses[0]
    target_audio=final.state.audio_addresses[0]
    copies.append((stock_audio,target_audio,ORIGINAL['size']-stock_audio))
    return sorted(copies,key=lambda row:row[1])


def checked_plain(name,old,new):
    if name.endswith('.txt'):
        from plugins.vn_gamemaker.scenario_va11 import VARIANT, Va11Script

        codec=Va11Script()
        config={'variant':VARIANT}
        before,after=(codec.parse(raw,config) for raw in (old,new))
        targets={unit.key:unit.source for unit in after.units}
        require(targets.keys()<={unit.key for unit in before.units})
        require(codec.render(before,{unit.key:targets.get(unit.key,'') for unit in before.units},config)==new)
    else:
        require(name=='answer/Her.png')
        raster=RasterImageCodec(IMAGE)
        before,after=(raster.decode(raw,PNG) for raw in (old,new))
        require(raster.encode(before,{frame.frame_id:frame.png for frame in after.frames},PNG)==new)


def write(item,original,target,destination,checkpoint):
    try:
        return write_native(item,original,target,destination,checkpoint)
    except (FormatError, GameAssetError) as error:
        raise PatchError('invalid_outputs') from error


def write_native(item,original,target,destination,checkpoint):
    name=item['name']
    transport=algorithm(name,item['path'],item['original'],item['output'])
    require(transport==item['payload']['algorithm'])
    before,after=item['original']['size'],item['output']['size']
    if name==NATIVE:
        require(item['original']==ORIGINAL)
        copies=validated_copies(original,target)
        return encode(original,target,destination,before,after,copies,checkpoint)

    checkpoint()
    require(0<before<=short_resize_stock_delta.MAX_TARGET_BYTES and 0<after<=4*1024**2)
    old,new=exact(original,0,before),exact(target,0,after)
    require(sha256(old).hexdigest()==item['original']['sha256']
            and sha256(new).hexdigest()==item['output']['sha256'])
    checked_plain(name,old,new)
    if transport==delta.ALGORITHM:
        return balanced(original,target,destination,before,after,checkpoint)
    encoded=SHORT_TRANSPORT[transport].encode(old,new)
    require(destination.write(encoded)==len(encoded))
    return dict(original_sha256=sha256(old).hexdigest(),output_sha256=sha256(new).hexdigest(),
                stock_copy_bytes=0,stock_xor_bytes=len(new),literal_bytes=0)
