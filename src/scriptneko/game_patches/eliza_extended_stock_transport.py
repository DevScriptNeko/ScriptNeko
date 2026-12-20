# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative writers for typed, verified Eliza source edits."""

from hashlib import sha256
from io import BytesIO

from plugins.vn_zachtronics_text import correspondence, texture
from plugins.vn_zachtronics_text.packedfont_archive import OPTIONS, PackedFontArchive
from scriptneko.game_patches import delta, delta_fixed_ranges, midblock_shrink, midblock_window
from scriptneko.game_patches import shifted_stock_delta, short_resize_stock_delta, short_stock_delta
from scriptneko.game_patches.eliza_frja_cumulative_stock import require
from scriptneko.game_patches.errors import PatchError
from scriptneko.sdk import FormatError, GameAssetError, RasterImageCodec


from . import large_texture_shrink_transport as large_shrink, short_stock_large_growth as growth


PNG = 'resource_loose_raster:raster'
FONT = 'vn_zachtronics_text:packedfont-page'
SMALL_WRITERS = {module.ALGORITHM:module for module in (
    short_stock_delta,short_resize_stock_delta,midblock_window,midblock_shrink,
)}


def algorithm(kind, baseline, target):
    require(type(baseline) is int and type(target) is int and 0<baseline<=delta.MAX_BYTES and 0<target<=delta.MAX_BYTES)
    if kind==FONT:
        require(baseline==target and baseline>=delta.BLOCK)
        return delta.ALGORITHM
    require(kind in (PNG,texture.FORMAT,correspondence.ID))
    if kind==texture.FORMAT and large_shrink.valid_sizes(baseline,target):
        return large_shrink.ALGORITHM
    if kind==texture.FORMAT and growth.valid_sizes(baseline,target):
        return growth.ALGORITHM
    if baseline==target<delta.BLOCK:
        return short_stock_delta.ALGORITHM
    for writer in (short_resize_stock_delta,midblock_window,midblock_shrink):
        if writer.valid_sizes(baseline,target):
            return writer.ALGORITHM
    require(kind!=correspondence.ID and target>=delta.BLOCK and baseline>=delta.BLOCK+target%delta.BLOCK)
    return delta.ALGORITHM


def image_prefix(kind, before, after):
    if kind==texture.FORMAT:
        codec,config,prefix=texture.Tex1002(),texture.CONFIG,texture.HEADER.size-4
    else:
        require(kind==PNG)
        codec,config,prefix=RasterImageCodec(PNG),{'format':'png'},8
    old,new=(codec.decode(raw,config) for raw in (before,after))
    require(tuple((f.frame_id,f.width,f.height) for f in old.frames)==
            tuple((f.frame_id,f.width,f.height) for f in new.frames))
    changes={later.frame_id:later.png for earlier,later in zip(old.frames,new.frames,strict=True)
             if earlier.png!=later.png}
    require(bool(changes) and codec.encode(old,changes,config)==after and before[:prefix]==after[:prefix])
    return prefix


def font_ranges(before,after):
    archive=PackedFontArchive()
    old,new=(archive.inspect(BytesIO(raw),OPTIONS) for raw in (before,after))
    require(old.members==new.members and old.state.pages==new.state.pages)
    bounds=tuple((page.start,page.end-page.start) for page in old.state.pages
                 if before[page.start:page.end]!=after[page.start:page.end])
    require(bool(bounds))
    return bounds


def verify_correspondence(before,after):
    codec=correspondence.ElizaCorrespondence()
    old,new=(codec.parse(raw,correspondence.CONFIG) for raw in (before,after))
    pairs=tuple(zip(old.units,new.units,strict=True))
    require(all((left.key,left.speaker)==(right.key,right.speaker) for left,right in pairs))
    changes={left.key:right.source for left,right in pairs if left.source!=right.source}
    require(bool(changes) and codec.render(old,changes,correspondence.CONFIG)==after)


def write(kind,before,after,output,checkpoint=lambda:None):
    require(type(before) is bytes and type(after) is bytes and before!=after)
    transport=algorithm(kind,len(before),len(after))
    try:
        if kind==FONT:
            return delta_fixed_ranges.encode(BytesIO(before),BytesIO(after),output,len(before),
                                             font_ranges(before,after),checkpoint)
        elif kind==correspondence.ID:
            verify_correspondence(before,after)
        else:
            prefix=image_prefix(kind,before,after)
            if transport==large_shrink.ALGORITHM:
                return large_shrink.encode(BytesIO(before),BytesIO(after),output,
                    original_size=len(before),output_size=len(after),checkpoint=checkpoint)
            if transport==growth.ALGORITHM:
                return growth.encode(BytesIO(before),BytesIO(after),output,
                    original_size=len(before),output_size=len(after),checkpoint=checkpoint)
            if transport==delta.ALGORITHM:
                return shifted_stock_delta.encode(BytesIO(before),BytesIO(after),output,len(before),
                                                  len(after),[(0,0,prefix)],checkpoint)
    except (FormatError,GameAssetError,ValueError) as error:
        raise PatchError('invalid_outputs') from error
    checkpoint()
    writer=SMALL_WRITERS[transport]
    changed=writer.encode(before,after)
    require(output.write(changed)==len(changed))
    return {'original_sha256':sha256(before).hexdigest(),'output_sha256':sha256(after).hexdigest(),
            'stock_copy_bytes':0,'stock_xor_bytes':len(after),'literal_bytes':0}
