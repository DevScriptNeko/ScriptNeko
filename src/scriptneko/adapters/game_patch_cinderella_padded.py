# SPDX-License-Identifier: GPL-3.0-only
"""Keep the Ren'Py archive member extent after a bounded WebM rebuild."""
from .game_patch_cinderella_graft import CLUSTER_LIMIT, copy_span, extent, padding
from .game_patch_webm import EBML, SEGMENT, elements


def write_extent_padded(prepared, output, stock_size, check):
    """Maintain exact inner offsets by placing EBML Void at the Segment tail."""
    prepared.seek(0,2)
    existing = prepared.tell()
    remaining = stock_size-existing
    if remaining == 0:
        copy_span(prepared,0,existing,output,check)
        return 0
    if not 2 <= remaining <= 96*1024**2:
        raise ValueError('Rebuilt WebM cannot occupy the existing archive extent')
    header, segment = elements(prepared,0,existing,2)
    assert (header.key,segment.key,segment.end) == (EBML,SEGMENT,existing)
    size_start = segment.start+4
    width = segment.data_start-size_start
    assert 1 <= width <= 8
    encoded = extent(segment.end-segment.data_start+remaining,width)
    copy_span(prepared,0,size_start,output,check)
    output.write(encoded)
    copy_span(prepared,segment.data_start,existing,output,check)
    while remaining > CLUSTER_LIMIT:
        check()
        chunk = CLUSTER_LIMIT-1 if remaining-CLUSTER_LIMIT == 1 else CLUSTER_LIMIT
        output.write(padding(chunk))
        remaining -= chunk
    output.write(padding(remaining))
    assert output.tell() == stock_size
    return stock_size-existing
