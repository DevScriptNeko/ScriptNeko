# SPDX-License-Identifier: GPL-3.0-only
"""Choose existing no-literal transports for the admitted Death Mark palette ZIPs."""

from hashlib import sha256
from io import BytesIO

from plugins.vn_death_mark_exgr import death_mark1_exgr_zip as exgr, death_mark1_indexed_bmp as bmp

from . import delta, short_resize_stock_delta as resize, short_stock_delta as short
from .death_mark_palette_stock_scope import CARRIERS
from .delta_shifted_xor import exact
from .errors import PatchError
from .norco_full_stock_delta import balanced, widths
from .reader import require


PROFILE = ('profile_death_mark_pc:steam-980830-exgr-rgb-palette','1.5.0')
PALETTE_START = 54


def original_info(name):
    size, pin = CARRIERS[name][:2]
    return {'size':size,'sha256':pin}


def selected(profile, plan, extras):
    if (profile.get('profile_id'),profile.get('version')) != PROFILE:
        return False
    files = plan['files']
    require(not extras and 0 < len(files) <= len(CARRIERS),'invalid_outputs')
    names = {row['name'] for row in files}
    require(len(names) == len(files) and names <= CARRIERS.keys(),'source_changed')
    for row in files:
        name = row['name']
        size,pin,_,_,sibling = CARRIERS[name]
        require((row['path'],row['size'],row['sha256']) == (name,size,pin),'source_changed')
        require(sibling is None or sibling in names,'source_changed')
    return True


def algorithm(name, path, original, output):
    require(name == path and name in CARRIERS and original == original_info(name),'source_changed')
    if original == output:
        return delta.ALGORITHM
    require(CARRIERS[name][2] is not None,'invalid_outputs')
    old, new = original['size'],output['size']
    require(type(new) is int and 0 < new <= exgr.MAX_ZIP,'invalid_outputs')
    if old < delta.BLOCK:
        if old == new:
            return short.ALGORITHM
        require(resize.valid_sizes(old,new),'invalid_outputs')
        return resize.ALGORITHM
    # The existing balanced writer needs windows no larger than the stock.
    # Never choose the generic literal fallback for an unsupported resize.
    widths(old,new)
    return delta.ALGORITHM


def verify_palette_only(stock, target, span, expected_pixel_sha256=None):
    begin, central, old_body = exgr.unwrap_zip(stock)
    _,_,new_body = exgr.unwrap_zip(target)
    low, high = span
    require(len(old_body) == len(new_body) and 0 <= low < high <= len(old_body),'invalid_outputs')
    palette_at, raster_at = low+PALETTE_START, low+bmp.PIXELS
    require(raster_at < high and old_body[:palette_at] == new_body[:palette_at]
            and old_body[raster_at:] == new_body[raster_at:],'output_changed')
    previous, updated = old_body[palette_at:raster_at], new_body[palette_at:raster_at]
    require(previous != updated and previous[3::4] == updated[3::4],'output_changed')
    bitmap = old_body[low:high]
    if expected_pixel_sha256 is not None:
        require(sha256(bitmap).hexdigest() == expected_pixel_sha256,'source_changed')
    bmp.layout(bitmap)
    require(exgr.repack(stock,begin,central,new_body) == target,'output_changed')


def write(item, original, target, output, checkpoint):
    from scriptneko.game_assets.contracts import GameAssetError

    before, after = item['original'],item['output']
    name = item['name']
    dialect = algorithm(name,item['path'],before,after)
    require(before != after and item['payload']['algorithm'] == dialect,'invalid_outputs')
    old, new = before['size'],after['size']
    require(original.seek(0,2) == old,'source_changed')
    require(target.seek(0,2) == new,'output_changed')
    checkpoint()
    stock, revised = exact(original,0,old),exact(target,0,new)
    require(sha256(stock).hexdigest() == before['sha256'],'source_changed')
    require(sha256(revised).hexdigest() == after['sha256'],'output_changed')
    _,_,span,bitmap_pin,_ = CARRIERS[name]
    try:
        verify_palette_only(stock,revised,span,bitmap_pin)
    except GameAssetError as error:
        raise PatchError('invalid_outputs') from error
    checkpoint()
    if dialect == delta.ALGORITHM:
        result = balanced(BytesIO(stock),BytesIO(revised),output,old,new,checkpoint)
    else:
        codec = short if dialect == short.ALGORITHM else resize
        wire = codec.encode(stock,revised)
        require(output.write(wire) == len(wire),'invalid_outputs')
        result = dict(original_sha256=before['sha256'],output_sha256=after['sha256'],literal_bytes=0)
    require(result['literal_bytes'] == 0 and result['original_sha256'] == before['sha256']
            and result['output_sha256'] == after['sha256'],'output_changed')
    return result
