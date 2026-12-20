# SPDX-License-Identifier: GPL-3.0-only
"""Gate No Sleep 1.18 HDR and 1.19 cubemap uploads and their stock-only delta."""
from .errors import PatchError
from . import nosleep_cube_sources
from . import delta, delta_shifted_xor
from scriptneko.adapters.nosleep_hdr_sources import SOURCES

IDS = frozenset(f'profile_nosleep_english_ui:{locale}-safe-roles'
                for locale in ('en', 'ja', 'zh-cn', 'zh-tw'))
STOCK = {record['name']: record for record in SOURCES.values()}


def supports(identity, version):
    from .nosleep_fixed_stock import supports as fixed
    return fixed({'version': version, 'profile_id': identity}) or (version == '1.18.0' and identity in IDS) or (version == '1.19.0' and identity in nosleep_cube_sources.IDS)


CUBES = {row['name']:row for row in nosleep_cube_sources.STOCK.values()}


def cube_scope(profile,name):
    return nosleep_cube_sources.supports(profile) and name in CUBES


def permits(profile, name):
    if cube_scope(profile,name):
        return True
    return supports(profile.get('profile_id'), profile.get('version')) and name in STOCK


def ensure(ok):
    if not ok:
        raise PatchError('invalid_outputs')


def algorithm(name, path, original, result):
    row = STOCK.get(name) or CUBES[name]
    ensure(name == path and (original['size'], original['sha256']) == (row['size'], row['sha256']))
    ensure(type(result['size']) is int and delta.BLOCK <= result['size'] <= 768 * 1024**2)
    return delta.ALGORITHM


def windows(reader, nodes, check):
    from plugins.vn_unity_container.nosleep_hdr import NodeStream, SerializedArchiveCodec, UNITY, VARIANT, describe
    parsed = SerializedArchiveCodec()
    ranges = []
    for node in nodes:
        if node.flags != 4:
            continue
        stream = NodeStream(reader, node)
        asset = parsed.inspect(stream, {'unity_version': UNITY, 'variant': VARIANT})
        for item in asset.members:
            if item.state.class_id != 28:
                continue
            check()
            start = asset.state.data_offset + item.state.relative_offset
            facts = describe(parsed.read(stream, start, min(8192, item.size)), UNITY, item.size,
                             allow_hdr=True, allow_blocks=True, allow_bc7=True, allow_streaming_mipmaps=True)
            if facts.stream_path:
                ensure(facts.stream_path.startswith('archive:/'))
                label = facts.stream_path.rsplit('/',1)[1].encode('ascii')
                matches = [part for part in nodes if part.name == label and part.flags == 0]
                ensure(len(matches) == 1 and 0 <= facts.stream_offset <= matches[0].size - facts.byte_count)
                first = matches[0].offset + facts.stream_offset
            else:
                ensure(0 <= facts.pixel_offset <= item.size - facts.byte_count)
                first = node.offset + start + facts.pixel_offset
            ranges.append((first, first + facts.byte_count, facts.native_format in (17,24)))
    return ranges


def replay_ordinary(name, original, target, check, cubes):
    from contextlib import ExitStack
    from tempfile import TemporaryFile
    from hashlib import file_digest
    from plugins.vn_unity_container.nosleep_complete import NoSleepAllBundle
    codec = NoSleepAllBundle()
    config = {'variant': codec.variant}
    a, b = [codec.inspect(stream, config) for stream in (original,target)]
    ensure(a.members == b.members)
    edits = {}
    with ExitStack() as stack:
        for record in a.members:
            check()
            with TemporaryFile() as x:
                y = stack.enter_context(TemporaryFile())
                codec.read_member(original,a,record.key,x,config)
                codec.read_member(target,b,record.key,y,config)
                x.seek(0)
                y.seek(0)
                if file_digest(x,'sha256').digest() == file_digest(y,'sha256').digest():
                    y.close()
                else:
                    y.seek(0)
                    edits[record.key] = y
        ensure(edits)
        base = stack.enter_context(TemporaryFile())
        codec.rebuild(original,a,edits,base,config)
        base.seek(0)
        copy_spans(name,base,target,check,ordinary=True,cubes=cubes)
    ensure(delta_shifted_xor.exact(original,0,12) == delta_shifted_xor.exact(target,0,12))
    return [(0,0,12)]


def copy_spans(name, original, target, check, *, ordinary=False, cubes=False, regular=False):
    from plugins.vn_unity_container.nosleep_hdr import Carrier, scoped_slots, samples, accept_samples
    from scriptneko.sdk import GameAssetError
    try:
        codec = Carrier()
        rows = STOCK.get(name,{}).get('textures',())
        before, src, old = scoped_slots(codec, original, rows, check)
        after, dst, new = scoped_slots(codec, target, rows, check)
        a,b = before.state, after.state
        if a.nodes != b.nodes and not ordinary:
            return replay_ordinary(name, original, target, check, cubes)
        ensure(a.nodes == b.nodes and len(a.blocks) == len(b.blocks) and old == new)
        if regular:
            from .nosleep_fixed_stock import pixels
            bounds = pixels(original,name)
            bounds.extend((offset,offset+sum(layout.spans),True) for offset,layout in old.values())
        else:
            bounds = windows(src, a.nodes, check)
        expected = {(offset, offset + sum(layout.spans)) for offset, layout in old.values()}
        ensure(expected == {(i,j) for i,j,hdr in bounds if hdr})
        special = False
        for offset, layout in old.values():
            size = sum(layout.spans)
            prior = samples(src,offset,size,check)
            edited = samples(dst,offset,size,check)
            if prior != edited:
                accept_samples(prior,edited,layout.dxgi_format,check)
                special = True
        if cubes:
            from .nosleep_cube import slots
            _,_,prior_faces = slots(original,codec,check)
            _,_,modified_faces = slots(target,codec,check)
            ensure(prior_faces == modified_faces)
            ensure({(n,k,s.size) for (n,k),s in prior_faces.items()} == set(CUBES[name]['slots']))
            for surface in prior_faces.values():
                bounds.append((surface.offset,surface.offset+surface.size,False))
                prior = samples(src,surface.offset,surface.size,check)
                edited = surface.export(dst,check)
                if surface.import_payload(prior,edited,check) != prior:
                    special = True
        ensure(special or regular)
        bounds.sort()
        ensure(all(left[1] <= right[0] for left,right in zip(bounds,bounds[1:])))
        copies = []
        for x,y in zip(a.blocks,b.blocks,strict=True):
            check()
            ensure((x.virtual,x.expanded) == (y.virtual,y.expanded))
            if (x.flags == y.flags and x.stored == y.stored and
                delta_shifted_xor.exact(original,x.physical,x.stored) == delta_shifted_xor.exact(target,y.physical,y.stored)):
                if copies and (copies[-1][0]+copies[-1][2],copies[-1][1]+copies[-1][2]) == (x.physical,y.physical):
                    first,second,n = copies.pop()
                    copies.append((first,second,n+x.stored))
                else:
                    copies.append((x.physical,y.physical,x.stored))
                continue
            pos = x.virtual
            limit = pos+x.expanded
            for start,end,_ in bounds:
                if end <= pos:
                    continue
                if start >= limit:
                    break
                while pos < start:
                    n = min(start-pos,65536)
                    ensure(src.read(pos,n) == dst.read(pos,n))
                    pos += n
                pos = min(limit,end)
            while pos < limit:
                n = min(limit-pos,65536)
                ensure(src.read(pos,n) == dst.read(pos,n))
                pos += n
        if not copies:
            ensure(delta_shifted_xor.exact(original,0,12) == delta_shifted_xor.exact(target,0,12))
            copies.append((0,0,12))
        return copies
    except (ValueError,GameAssetError) as problem:
        raise PatchError('output_changed') from problem

