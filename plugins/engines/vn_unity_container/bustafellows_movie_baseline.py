# SPDX-License-Identifier: GPL-3.0-only
"""Exact BUSTAFELLOWS prepared-movie carrier admission."""
from hashlib import sha256

from scriptneko.sdk import ArchiveIndex, GameAssetError
from .bundle_textures import RangeReader
from .circus_storage import BLOCK, CONFIG, CircusBundle
from .wee3_hd_movie_baseline import webm


ID = 'vn_unity_container:bustafellows-movie-baseline'
CAB = b'CAB-bce0a639cb2bd429155a356006be46ff'
CAB_SIZE = 17065
RESOURCE_SIZE = 1087460314
STOCK_SIZE = 1078766049
STOCK_HASH = 'd613695f83fa71b64468af9460cc7db67ab7e49439dc12e234db933df5eacf82'
ORIGINAL_VARIANT = 'bustafellows-steam-movie-carrier-v1'
ANCHORS = (
    ('mv_32', 11613300, 125931882),
    ('mv_15', 137545182, 11675337),
    ('mv_13', 149220519, 10162026),
    ('mv_05', 159382545, 6633979),
    ('mv_26', 166016524, 56584909),
    ('mv_12', 222601433, 10056799),
    ('mv_04', 232658232, 8303566),
    ('mv_28', 240961798, 96173260),
    ('mv_02', 337135058, 21819743),
    ('mv_19', 358954801, 665771),
    ('mv_20', 362020494, 760037),
    ('mv_16', 362780531, 11265784),
    ('mv_31', 374046315, 109887476),
    ('mv_29', 483933791, 84527586),
    ('mv_17', 568461377, 10332835),
    ('mv_21', 584732183, 47061679),
    ('mv_27', 631793862, 87658275),
    ('mv_30', 719452137, 78576770),
    ('mv_23', 798028907, 47108892),
    ('mv_18', 845137799, 10307790),
    ('mv_06', 855445589, 10322372),
    ('mv_24', 876616329, 45921521),
    ('mv_14', 922537850, 9639771),
    ('mv_01', 940048903, 23086849),
    ('mv_22', 969435301, 46615432),
    ('mv_25', 1016050733, 46271281),
    ('mv_11', 1062322014, 25138300),
)
CHUNK = 65536


def require(value, message):
    if not value:
        raise GameAssetError('invalid', message)


class Carrier(CircusBundle):
    def inspect(self, stream, config=CONFIG):
        result = self._inspect(stream, config, private_node_limit=2 * 1024**3)
        state = result.state
        require(state.format == 6 and state.flags == 0x43 and not any(state.metadata[:16])
                and not state.header_padding and not state.data_padding,
                'The BUSTAFELLOWS UnityFS movie header changed')
        require(tuple((node.name,node.offset,node.size,node.flags) for node in state.nodes) ==
                ((CAB,0,CAB_SIZE,4),(CAB+b'.resource',CAB_SIZE,RESOURCE_SIZE,0)),
                'The BUSTAFELLOWS video nodes or extents changed')
        require(len(state.blocks) == 8297 and all(0 < block.expanded <= BLOCK and block.flags in (0,3)
                                                  for block in state.blocks),
                'The BUSTAFELLOWS movie storage block layout changed')
        return result


def compare_blocks(codec, original, edited, before, after, checkpoint):
    copy_ranges = []
    for stock, prepared in zip(before.blocks, after.blocks, strict=True):
        checkpoint()
        require((stock.virtual,stock.expanded) == (prepared.virtual,prepared.expanded),
                'A prepared movie changed virtual UnityFS block boundaries')
        old = codec._read(original, stock.physical, stock.stored)
        new = codec._read(edited, prepared.physical, prepared.stored)
        if (old,stock.flags) == (new,prepared.flags):
            if copy_ranges:
                source_at, target_at, length = copy_ranges[-1]
                if (source_at + length, target_at + length) == (stock.physical, prepared.physical):
                    copy_ranges[-1] = (source_at, target_at, length + stock.stored)
                    continue
            copy_ranges.append((stock.physical, prepared.physical, stock.stored))
            continue
        start, stop = stock.virtual, stock.virtual + stock.expanded
        intersections = [(max(CAB_SIZE+offset-start,0), min(CAB_SIZE+offset+size-start,stock.expanded))
                         for _,offset,size in ANCHORS if CAB_SIZE+offset < stop and start < CAB_SIZE+offset+size]
        require(intersections, 'The supplied UnityFS archive changed outside the qualified video extents')
        if intersections == [(0,stock.expanded)]:
            continue
        old = codec._decode(old, stock.expanded, stock.flags, BLOCK)
        new = codec._decode(new, prepared.expanded, prepared.flags, BLOCK)
        end = 0
        for lo, hi in intersections:
            require(old[end:lo] == new[end:lo], 'A replacement modified bytes belonging to another asset')
            end = hi
        require(old[end:] == new[end:], 'A replacement modified bytes belonging to another asset')
    return tuple(copy_ranges)


def region_digest(reader, start, size, checkpoint):
    digest = sha256()
    for offset in range(0,size,CHUNK):
        checkpoint()
        digest.update(reader.read(start+offset,min(size-offset,CHUNK)))
    return digest.digest()


class BustafellowsMovieBaseline:
    api_version = 1
    version = '1.0.0'
    codec_id = ID
    can_write = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    @staticmethod
    def validate_config(config):
        if dict(config) != {'variant':ORIGINAL_VARIANT}:
            raise GameAssetError('config', 'Select the exact BUSTAFELLOWS movie carrier variant')

    def inspect(self, source, config):
        self.validate_config(config)
        # This carrier is a captured original, so its 1 GiB media resource
        # never enters the SDK as one editable archive member.
        carrier = Carrier(self.cancellation).inspect(source)
        if carrier.state.size != STOCK_SIZE:
            raise GameAssetError('source_fingerprint', 'Expected the exact BUSTAFELLOWS movie original size')
        return ArchiveIndex(ID, ())

    def read_member(self, source, index, member_key, output, config):
        raise GameAssetError('unknown_member', 'This pinned movie carrier exposes no separate editable member')

    def rebuild(self, source, index, replacements, output, config):
        if source is output or index != self.inspect(source, config) or replacements:
            raise GameAssetError('contract', 'The captured BUSTAFELLOWS original supports only exact immutable copy')
        source.seek(0)
        digest = sha256()
        remaining = STOCK_SIZE
        while remaining:
            if self.cancellation is not None:
                self.cancellation.check()
            block = source.read(min(1024**2,remaining))
            require(0 < len(block) <= remaining and output.write(block) == len(block),
                    'The captured BUSTAFELLOWS original could not be copied exactly')
            digest.update(block)
            remaining -= len(block)
        require(not source.read(1) and digest.hexdigest() == STOCK_HASH, 'The captured BUSTAFELLOWS original changed')

    def verify_prepared_bundle(self, original, edited, checkpoint, *, include_copy_ranges=False):
        codec = Carrier(self.cancellation)
        stock, supplied = codec.inspect(original), codec.inspect(edited)
        head, current = stock.state, supplied.state
        require(head.prefix[:head.size_field] == current.prefix[:current.size_field],
                'A replacement changed the Unity player header')
        copy_ranges = compare_blocks(codec, original, edited, head, current, checkpoint)
        baseline, target = RangeReader(original,codec,stock), RangeReader(edited,codec,supplied)
        require(baseline.read(0,CAB_SIZE) == target.read(0,CAB_SIZE),
                'A replacement changed the native VideoClip descriptors')
        changes = []
        for name, offset, size in ANCHORS:
            start = CAB_SIZE+offset
            if region_digest(baseline,start,size,checkpoint) == region_digest(target,start,size,checkpoint):
                continue

            def read(at, length):
                require(0 <= at <= at+length <= size and length <= CHUNK,
                        'A prepared WebM element escaped its native movie extent')
                return target.read(start+at,length)

            webm(read,size)
            changes.append(name)
        require(changes, 'The supplied archive has no qualified movie changes')
        return (tuple(changes), copy_ranges) if include_copy_ranges else tuple(changes)
