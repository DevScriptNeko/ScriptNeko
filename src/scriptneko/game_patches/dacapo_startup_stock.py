# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative payloads for the exact English Da Capo static startup recipe."""

from hashlib import sha256
from struct import unpack_from

from scriptneko.game_patches import delta, short_resize_stock_delta as resize
from scriptneko.game_patches.delta_shifted_xor import encode as shifted, exact
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.norco_full_stock_delta import balanced, widths
from scriptneko.game_patches.reader import require

from scriptneko.game_library.paths import open_readonly
from scriptneko.plugin_layout import plugin_directory
from scriptneko.resources import application_root

START_HASH = 'c6f746e1bc1861253dd92230b811f14f08b6815e66a7adfcafe5754346cbd344'
START_BYTES = 23944
OFL = 'cee9892f9f0cc8fe882c9e9537ee6a89621d86ee7ceaf70b02e2b2b1c25c061a'


def font_notice():
    root = application_root()
    try:
        package = plugin_directory(root / 'plugins', 'vn_unity_container')
        relative = (package / 'circus_startup_glyph_OFL.txt').relative_to(root).as_posix()
        with open_readonly(root, relative, prevent_changes=True) as stream:
            notice = stream.read(16385)
    except (OSError, ValueError) as error:
        raise PatchError('invalid_outputs') from error
    require(len(notice) <= 16384 and sha256(notice).hexdigest()==OFL, 'invalid_outputs')
    return notice



PROFILE = ('profile_da_capo_3_r:windows-steam-en-circus-startup-with-polish-font','1.10.0')
START = 'DC3_Data/level0'
STOCK = {
    START: (START_BYTES,START_HASH),
    'DC3_Data/StreamingAssets/script0': (4484888, 'ee81c38c2bfd661a2d93912371fbc8ba9e63002a0a7dc216f424e8fba3726510'),
    'DC3_Data/StreamingAssets/bg0': (340967284, '5f347d2a0edefbdeef154604e121e9e9e256114a2c73d5a9ce552ec9a8d3a26f'),
    'DC3_Data/StreamingAssets/event0': (675861683, 'ae3b583f150017648a0f69d189393f2041555eee3fccd495156bd1217bb5d720'),
    'DC3_Data/StreamingAssets/face0': (91085113, '0526085019afdbf2142f910457e0c2acac66b099f8aa81b5aaf127e66b67b303'),
    'DC3_Data/StreamingAssets/stand0': (74839493, 'ce58138d205b72325aec46748546f64f3d27edcca3176c9cb470fc3f6277d445'),
    'DC3_Data/StreamingAssets/stand1': (73880086, '0e89bf5d6288af0c9741fc7e9e5faa87cd500702ee7ce4f51b567e3875c86d01'),
    'DC3_Data/StreamingAssets/stand2': (182796535, '005b20ed9c417ffd97299447107b9f94a1fd83bed5e63c05982eb63d6b712ed8'),
    'DC3_Data/StreamingAssets/stand3': (440399371, 'ae96c960754d1ca11c7fa3f9a7b005770ac23144ca68b5567e47d676df0cf011'),
    'DC3_Data/StreamingAssets/stand4': (65507038, '4c400063c81c9af5d02f6cfe5f38ffb91e9acfbad65c7796de6f6b06ab542a95'),
    'DC3_Data/StreamingAssets/system0': (89930122, 'dfc13e4e5194b76f5d067b7bdb798a1c460c04b9b9b245e051df41e888481848'),
    'DC3_Data/StreamingAssets/anim0': (211519043, '927b125a16f468a34182a8b3f26adfacb40ffaa72baf3a0c8ace37723bae15f5'),
    'DC3_Data/resources.assets': (1230144, '110ee434d1652f6d29ec8177d04a61bba919886d84aedf89905026991ef063a7'),
    'DC3_Data/resources.assets.resS': (262144, 'bb8107bfe6b38713fcc7574426c42126dd5290b807a8db408c456f6130e3aaaa'),
    'DC3_Data/sharedassets0.assets': (1155280, 'dea3e96ffacecd0628978f4b418a9e97ac83d981fd2645fb3b13855e05337949'),
    'DC3_Data/sharedassets0.assets.resS': (731204, '55ee38d9621b825d451311ee4d646c3ed273195d2320969bdfd3c368f44c73b8'),
}
ASSET_SUFFIXES = ('.assets','.assets.resS')
MAX_GROWTH = 128*1024**2


def stock_receipt(name,path):
    require(name==path and name in STOCK,'source_changed')
    size,pin = STOCK[name]
    return {'size':size,'sha256':pin}


def selected(profile, plan, outputs):
    if (profile.get('profile_id'),profile.get('version')) != PROFILE:
        return False
    require(tuple(profile.get('source_locales',()))==('en',),'invalid_outputs')
    rows = plan['files']
    require(len(rows)==len(STOCK) and {row['name'] for row in rows}==set(STOCK),'source_changed')
    for row in rows:
        name,path = row['name'],row['path']
        before = stock_receipt(name,path)
        require(row=={'name':name,'path':path,**before},'source_changed')
        algorithm(name,path,before,{key:outputs[name][key] for key in before})
    return True


def algorithm(name,path,before,after):
    require(before==stock_receipt(name,path),'source_changed')
    if before==after:
        return None
    size,new = before['size'],after['size']
    require(type(new) is int and 0<new<=size+MAX_GROWTH,'invalid_outputs')
    if name==START:
        require(new>size and resize.valid_sizes(size,new),'invalid_outputs')
        return resize.ALGORITHM
    if name.endswith(ASSET_SUFFIXES):
        require(new>=size,'invalid_outputs')
    widths(size,new)
    return delta.ALGORITHM


def retained_body(original,target,name,before,after,checkpoint):
    if name.endswith('.assets'):
        a = exact(original,0,20)
        b = exact(target,0,20)
        stock_header = unpack_from('>4I',a)
        new_header = unpack_from('>4I',b)
        offset = stock_header[3]
        require(stock_header==(new_header[0],before,17,new_header[3]) and new_header[1:3]==(after,17)
                and a[16:20]==b[16:20]==bytes(4) and 20<offset<before,'output_changed')
    else:
        offset = 0
    for position in range(offset,before,delta.CHUNK):
        checkpoint()
        count = min(before-position,delta.CHUNK)
        require(exact(original,position,count)==exact(target,position,count),'output_changed')
    return [(offset,offset,before-offset)]


def circus_spans(original, target, check):
    """Match unchanged compressed blocks even when the UnityFS directory grew."""
    from bisect import bisect_left
    from plugins.vn_unity_container.circus_storage import CircusBundle

    archive = CircusBundle()
    before = archive.inspect(original).state
    after = archive.inspect(target).state
    require(before.nodes[0].name == after.nodes[0].name, 'output_changed')
    positions = {}
    for block in before.blocks:
        check()
        data = exact(original, block.physical, block.stored)
        key = block.expanded, block.stored, sha256(data).digest()
        positions.setdefault(key, []).append(block.physical)
    spans = []
    for block in after.blocks:
        check()
        at = block.physical
        data = exact(target, at, block.stored)
        matches = positions.get((block.expanded, block.stored, sha256(data).digest()))
        if not matches:
            continue
        i = bisect_left(matches, at)
        source = min(matches[max(i-1, 0):i+1], key=lambda pos: abs(pos-at))
        if spans:
            start, dest, length = spans[-1]
            if dest + length == at and (j := bisect_left(matches, start+length)) < len(matches) and matches[j] == start+length:
                source = start + length
                spans[-1] = (start, dest, length + block.stored)
            else:
                spans.append((source, at, block.stored))
        else:
            spans.append((source, at, block.stored))
        require(exact(original, source, block.stored) == data, 'output_changed')
    return spans


def write(original,target,destination,item,checkpoint=None,progress=None):
    name,path = item['name'],item['path']
    before,after = item['original'],item['output']
    dialect = algorithm(name,path,before,after)
    require(dialect is not None and item['payload']['algorithm']==dialect,'invalid_outputs')
    width,new = before['size'],after['size']
    require(original.seek(0,2)==width,'source_changed')
    require(target.seek(0,2)==new,'output_changed')
    check = checkpoint or (lambda:None)
    check()
    if name==START:
        from plugins.vn_unity_container.circus_startup import read_scene
        base,edited = exact(original,0,width),exact(target,0,new)
        try:
            recovered,_ = read_scene(edited)
        except ValueError as error:
            raise PatchError('output_changed') from error
        require(recovered==base,'source_changed')
        destination.write(resize.encode(base,edited))
        result = {'original_sha256':sha256(base).hexdigest(),'output_sha256':sha256(edited).hexdigest(),
                  'stock_copy_bytes':0,'stock_xor_bytes':new,'literal_bytes':0}
    elif name.endswith(ASSET_SUFFIXES):
        spans = retained_body(original,target,name,width,new,check)
        result = shifted(original,target,destination,width,new,spans,check)
    else:
        spans = circus_spans(original,target,check)
        result = (shifted(original,target,destination,width,new,spans,check) if spans else
                  balanced(original,target,destination,width,new,check))
    require(result['original_sha256']==before['sha256'],'source_changed')
    require(result['output_sha256']==after['sha256'],'output_changed')
    if progress:
        progress(new)
    return result
