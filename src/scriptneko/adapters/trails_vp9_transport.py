# SPDX-License-Identifier: GPL-3.0-only
"""Reuse the FPAC stock-only delta with independently verified WebM offsets."""

from gzip import GzipFile
from hashlib import sha256
from struct import pack

from scriptneko.game_patches import delta
from scriptneko.game_patches.reader import hash_stream
from scriptneko.game_patches import fpac_stock_delta
from scriptneko.game_patches import fpac_delta_layout as wire_fpac

from . import trails_vp9_ebml as ebml
from . import trails_vp9_splice as splice


def member_entry(source, size, member):
    source.seek(0)
    rows, _, _ = wire_fpac.directory(source, size)
    entry, = (row for row in rows if row.name == member)
    return entry


def alignment(before, after):
    old_head, old_segment = ebml.elements(before,0,len(before))
    new_head, new_segment = ebml.elements(after,0,len(after))
    assert old_head.code==new_head.code==0x1a45dfa3 and old_segment.code==new_segment.code==splice.SEGMENT
    pairs=zip(ebml.elements(before,old_segment.body,old_segment.end),
              ebml.elements(after,new_segment.body,new_segment.end),strict=True)
    spans=[(0,new_segment.body,0)]
    for original,current in pairs:
        assert original.code==current.code
        if original.end-original.start != current.end-current.start:
            assert original.code==splice.CLUSTER
            continue
        mapped=(current.start,current.end,original.start-current.start)
        if spans[-1][1]==mapped[0] and spans[-1][2]==mapped[2]:
            spans[-1]=(spans[-1][0],mapped[1],mapped[2])
        else:
            spans.append(mapped)
    return spans


def encode(original, changed, wire, stock_size, edited_size, members, checkpoint=lambda: None):
    if not 2*delta.BLOCK <= min(stock_size,edited_size) <= max(stock_size,edited_size) <= delta.MAX_BYTES:
        raise ValueError('Invalid exact FPAC stock/target extents')
    base_pairs = fpac_stock_delta.directory_pairs

    def aligned_pairs(source, edited, before_size, after_size):
        fallback = base_pairs(source, edited, before_size, after_size)
        for member, movie_alignment in members.items():
            checkpoint()
            before = member_entry(source, before_size, member)
            after = member_entry(edited, after_size, member)
            extent = (after.offset, after.offset + min(before.length, after.length), before.offset-after.offset)
            if fallback.count(extent) != 1:
                raise ValueError('Cannot identify the exact changed WebM member alignment in FPAC')
            aligned = []
            last = 0
            if movie_alignment is None:
                source.seek(before.offset)
                edited.seek(after.offset)
                older, newer = source.read(before.length), edited.read(after.length)
                assert len(older)==before.length and len(newer)==after.length
                movie_alignment=alignment(older,newer)
            for first, stop, shift in movie_alignment:
                if not (last <= first < stop <= after.length and 0 <= first+shift < stop+shift <= before.length):
                    raise ValueError('Out-of-range nested WebM relocation span')
                aligned.append((after.offset+first, after.offset+stop, shift+before.offset-after.offset))
                last = stop
            index = fallback.index(extent)
            fallback[index:index+1]=aligned
        return fallback

    spans=aligned_pairs(original,changed,stock_size,edited_size)
    stops=[span[1] for span in spans]
    original.seek(0)
    original_pin=hash_stream(original,stock_size,checkpoint)
    assert original_pin['size']==stock_size
    changed.seek(0)
    output_pin=sha256()
    position=copied=xored=0
    with GzipFile(fileobj=wire,mode='wb',compresslevel=6,mtime=0,filename='') as packed:
        packed.write(delta.MAGIC+pack('<QQ',stock_size,edited_size))
        while position<edited_size:
            checkpoint()
            remaining=edited_size-position
            width=delta.BLOCK if remaining>=2*delta.BLOCK else remaining
            assert delta.BLOCK<=width<=delta.CHUNK
            anchor=fpac_stock_delta.old_position(spans,stops,position,width,stock_size)
            original.seek(anchor)
            before,after=original.read(width),changed.read(width)
            assert len(before)==len(after)==width
            output_pin.update(after)
            if before==after and width==delta.BLOCK:
                packed.write(b'C'+pack('<QI',anchor,width))
                copied+=width
            else:
                packed.write(b'X'+pack('<QI',anchor,width))
                packed.write(delta._xor(before,after))
                xored+=width
            position+=width
        assert not changed.read(1)
        packed.write(b'E')
    return dict(original_sha256=original_pin['sha256'],output_sha256=output_pin.hexdigest(),
                stock_copy_bytes=copied,stock_xor_bytes=xored,literal_bytes=0)


def verify(stock, edited, room, member, movie_alignment):
    payload = room / 'stock-relative.snd'
    reopened = room / 'stock-relative.pac'
    stock_size, edited_size = stock.stat().st_size, edited.stat().st_size
    with stock.open('rb') as original, edited.open('rb') as changed, payload.open('xb') as wire:
        result = encode(original,changed,wire,stock_size,edited_size,{member:movie_alignment})
    with stock.open('rb') as original, payload.open('rb') as wire, reopened.open('xb') as result_file:
        restored = delta.decode(original, wire, result_file, original_size=stock_size,
                                output_size=edited_size, algorithm=delta.ALGORITHM)
    assert restored['sha256'] == result['output_sha256'] and restored['size'] == edited_size
    assert result['literal_bytes'] == 0 and result['stock_copy_bytes'] > edited_size * 0.8
    return reopened, dict(result, compressed_transport_bytes=payload.stat().st_size,
                          physical_alignment_count=len(movie_alignment), decoder=delta.ALGORITHM)
