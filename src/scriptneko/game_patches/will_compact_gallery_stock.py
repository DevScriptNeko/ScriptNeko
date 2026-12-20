# SPDX-License-Identifier: GPL-3.0-only
"""Stock-based patch streams for the exact compact WILL retail gallery."""
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.shifted_stock_delta import encode, exact
from scriptneko.sdk import GameAssetError
from plugins.vn_will_gallery.native import VARIANT, WillCompactGalleryArchive


STOCK_SHA = '77a41f0f64b124b90cc95c935d2f4ccbb04ed7ef3ee4dbeecdd553dc3acc7126'
SOURCE = 'WILL_Data/StreamingAssets/AssetBundles/cg-retail.bundle'
CONFIG = {'variant':VARIANT,'offset':425}


def native_blocks(reader,stream):
    archive = reader.inspect(stream,CONFIG)
    wrapper = archive.state
    inner = wrapper.native.state.bundle_index.state
    return wrapper.prefix, inner.blocks


def unchanged_ranges(original, target, old, new, checkpoint):
    prefix, earlier = old
    revised_prefix, later = new
    if (prefix!=revised_prefix or len(earlier)>len(later)
            or any((left.virtual,left.expanded)!=(right.virtual,right.expanded)
                   for left,right in zip(earlier,later))):
        raise PatchError('invalid_outputs')
    copies = [(0,0,len(prefix))]
    for before,after in zip(earlier,later):
        checkpoint()
        if before.stored!=after.stored:
            continue
        source_offset = len(prefix)+before.physical
        target_offset = len(prefix)+after.physical
        if exact(original,source_offset,before.stored)!=exact(target,target_offset,after.stored):
            continue
        source_start, target_start, length = copies[-1]
        if source_start+length==source_offset and target_start+length==target_offset:
            copies[-1] = (source_start,target_start,length+before.stored)
        else:
            copies.append((source_offset,target_offset,before.stored))
    return tuple(copies)


def write(item,original,target,output,checkpoint=lambda:None):
    if (item['name']!=SOURCE or item['path']!=SOURCE or item['original']['sha256']!=STOCK_SHA
            or not 1<=item['output']['size']<=item['original']['size']+8*1024**2):
        raise PatchError('invalid_outputs')
    archive = WillCompactGalleryArchive()
    try:
        old,new = native_blocks(archive,original),native_blocks(archive,target)
        copies = unchanged_ranges(original,target,old,new,checkpoint)
    except GameAssetError as error:
        raise PatchError('invalid_outputs') from error
    built = encode(original,target,output,item['original']['size'],item['output']['size'],copies,checkpoint)
    if built['original_sha256']!=STOCK_SHA or built['output_sha256']!=item['output']['sha256'] or built['literal_bytes']:
        raise PatchError('output_changed')
    return built
