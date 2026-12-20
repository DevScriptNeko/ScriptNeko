# SPDX-License-Identifier: GPL-3.0-only
"""Encode only the fixed native Root Letter sharedassets2 texture extents against stock."""

from hashlib import sha256
from io import BytesIO

from plugins.vn_unity_container.root_letter_assets import RootLetterAssets
from plugins.vn_unity_container.root_letter_texture import projection
from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.reader import require
from scriptneko.sdk import NativePackageContext


PROFILE = 'profile_root_letter_wmv:steam-windows-en-prepared-v4','1.3.0'
ASSET = 'RootLetter_Data/sharedassets2.assets'
STREAM = ASSET+'.resS'
ASSET_SIZE,ASSET_PIN = 146416,'1a8ecc8b6faf4295b3c5498ec7904352d6ae9157e0d4a04a7d39d1c18f97b01f'
STREAM_SIZE,STREAM_PIN = 12862720,'97ab3a76c78346ea1e97b6199948f6c1b40933ae228d65976ad535bc5516b20e'
CFG = {'variant':'root-letter-resources-stream-v1','resource':'sharedassets2'}
CONTEXT = NativePackageContext('en','pl')


def applies(profile,item):
    return (profile.get('profile_id'),profile.get('version'))==PROFILE and item.get('name')==item.get('path')==STREAM


def changed_pixels(before,after,texture):
    source = before[texture.offset:texture.offset+texture.length]
    output = after[texture.offset:texture.offset+texture.length]
    if source==output:
        return []
    mode,layout = projection(texture.header+source)
    require(projection(texture.header+output)==(mode,layout),'output_changed')
    changes = []
    for i,(stock,new) in enumerate(zip(source,output,strict=True)):
        if stock==new:
            continue
        if mode==10:
            require(i%8>=4,'output_changed')
        elif mode==12:
            require(2<=i%16<8 or 12<=i%16<16,'output_changed')
        else:
            require(mode in (3,5),'output_changed')
        changes.append(texture.offset+i)
    return changes


def unchanged_ranges(before,after,slots,check):
    cursor = 0
    changed = []
    for texture in slots:
        check()
        require(before[cursor:texture.offset]==after[cursor:texture.offset],'output_changed')
        changed.extend(changed_pixels(before,after,texture))
        cursor = texture.offset+texture.length
    require(bool(changed) and before[cursor:]==after[cursor:],'output_changed')
    ranges = []
    cursor = 0
    for offset in changed:
        if offset>cursor:
            ranges.append((cursor,cursor,offset-cursor))
        cursor = offset+1
    if cursor<len(before):
        ranges.append((cursor,cursor,len(before)-cursor))
    return ranges


def write(profile,item,original,target,companion,companion_target,destination,checkpoint=None):
    check = checkpoint or (lambda:None)
    require(applies(profile,item),'invalid_outputs')
    require(item['original']=={'size':STREAM_SIZE,'sha256':STREAM_PIN},'source_changed')
    require(item['output']['size']==STREAM_SIZE,'output_changed')
    check()
    stock = exact(original,0,STREAM_SIZE)
    assets = exact(companion,0,ASSET_SIZE)
    require(companion.seek(0,2)==ASSET_SIZE and sha256(assets).hexdigest()==ASSET_PIN
            and sha256(stock).hexdigest()==STREAM_PIN,'source_changed')
    require(companion_target.seek(0,2)==ASSET_SIZE and exact(companion_target,0,ASSET_SIZE)==assets,'output_changed')
    native = RootLetterAssets()
    index,_,bindings = native.snapshot({ASSET:BytesIO(assets),STREAM:BytesIO(stock)},CFG,CONTEXT)
    textures = tuple(sorted((value.texture for value in bindings.values() if value.texture is not None),key=lambda row:row.offset))
    require(len(textures)==len(index.members)==43 and all(not row.inline for row in textures),'invalid_outputs')
    revised = exact(target,0,STREAM_SIZE)
    safe = unchanged_ranges(stock,revised,textures,check)
    proof = encode(original,target,destination,STREAM_SIZE,STREAM_SIZE,safe,check)
    require(proof['original_sha256']==STREAM_PIN and proof['output_sha256']==item['output']['sha256']
            and proof['literal_bytes']==0,'output_changed')
    return proof
