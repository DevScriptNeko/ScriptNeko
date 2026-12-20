# SPDX-License-Identifier: GPL-3.0-only
"""Find native packet copy ranges for one verified equal-size RPA movie member."""
from itertools import zip_longest

from scriptneko.game_patches.delta import BLOCK

from .game_patch_cinderella_webm import CinderellaOpening


def native_video_ranges(stock, padded, offset, checkpoint):
    before = CinderellaOpening(stock,checkpoint,pinned_stock=True)
    after = CinderellaOpening(padded,checkpoint)
    if before.headers != after.headers:
        raise ValueError('WebM stream headers do not match the verified pairing')
    result = []
    for original, edited in zip_longest(before.packets(1),after.packets(1)):
        checkpoint()
        if original is None or edited is None or (original.pts,original.flags)!=(edited.pts,edited.flags):
            raise ValueError('WebM packet order differs from the verified pairing')
        size = len(original.payload)
        if size >= BLOCK and original.payload == edited.payload:
            result.append((offset+stock.tell()-size,offset+padded.tell()-size,size))
    return tuple(result)


def equal_outer_ranges(stock, output, stock_size, output_size, movie_bounds, checkpoint):
    """Find corresponding equal bytes outside the rewritten archive member."""
    start,end = movie_bounds
    common_size = min(stock_size,output_size)
    if not 0 <= start < end <= common_size:
        raise ValueError('RPA movie extent exceeds its verified archive pair')
    matches = []
    for first,stop in ((0,start),(end,common_size)):
        stock.seek(first)
        output.seek(first)
        run = None
        for position in range(first,stop,BLOCK):
            checkpoint()
            size = min(BLOCK,stop-position)
            native, new = stock.read(size), output.read(size)
            if len(native)!=size or len(new)!=size:
                raise ValueError('RPA source or export ended before its pinned boundary')
            if native == new:
                if run is None:
                    run = position
            elif run is not None:
                matches.append((run,run,position-run))
                run = None
        if run is not None and stop-run >= BLOCK:
            matches.append((run,run,stop-run))
    return tuple(matches)
