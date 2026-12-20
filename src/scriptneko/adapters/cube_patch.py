# SPDX-License-Identifier: GPL-3.0-only
"""Merge an exact-format HDR Cubemap into a sealed native OXENFREE output pair."""

from hashlib import sha256
from io import BytesIO
from struct import pack, unpack_from

from scriptneko.adapters.game_patch_if_found_hdr import require


VERSION = '6000.0.59f2'
CONFIG = {'variant': 'serialized-v17-v21-v22-windows-little-v1', 'unity_version': VERSION}
HEADER = 148
META_AT = 116
PIXELS = {95: (131232, 16384, 0xA1007), 10: (1048560, 1024, 0x2100F)}
LIMIT = 512 * 1024**2
BLOCK = 1024**2


def pixels(raw, dxgi):
    count, pitch, flags = PIXELS[dxgi]
    require(type(raw) is bytes and len(raw) == HEADER + count and raw[:4] == b'DDS ',
            'The Cubemap requires a bounded DX10 DDS with all mip levels')
    header = unpack_from('<36I', raw, 4)
    require(header[0] == 124 and header[1] & flags == flags and header[2:7] == (128,128,pitch,0,8)
            and header[18:21] == (32,4,int.from_bytes(b'DX10','little'))
            and header[26] & 0x401008 == 0x401008 and header[27] & 0xFE00 == 0xFE00
            and header[31:35] == (dxgi,3,4,1),
            'The Cubemap must keep its native format, six faces, 128 × 128 geometry and eight mip levels')
    return raw[HEADER:]


def payload(codec, source, index, member):
    out = BytesIO()
    codec.read_member(source,index,member.key,out,CONFIG)
    return out.getvalue()


def cube(codec, source, index, route):
    candidates = [member for member in index.members if member.state.class_id == 89
                  and member.state.path_id == route['path_id']]
    require(len(candidates) == 1, 'The expected native Cubemap record is unavailable', 'lineage')
    record, = candidates
    data = payload(codec,source,index,record)
    stamp = pack('<QI',route['stock_offset'],PIXELS[route['dxgi']][0])
    require(len(data) == 236 and sha256(data).hexdigest() == route['object_sha256']
            and data[META_AT:META_AT+len(stamp)] == stamp,
            'The sealed native Cubemap header does not match its original layout', 'source_changed')
    return record, data


def copy_sidecar(source, output, stock_size, stock_sha256, check):
    source.seek(0)
    exact = sha256()
    copied = 0
    while block := source.read(BLOCK):
        check()
        if copied < stock_size:
            exact.update(block[:stock_size-copied])
        copied += len(block)
        require(copied <= LIMIT and output.write(block) == len(block),
                'The sealed native sidecar exceeds its reviewed size limit', 'limit')
    require(copied >= stock_size and exact.hexdigest() == stock_sha256,
            'The output sidecar lost its original byte prefix', 'source_changed')
    return copied


def compose_pair(codec, source, sidecar, scene_path, stream_path, route, prepared, check):
    incoming = pixels(prepared,route['dxgi'])
    before = codec.inspect(source,CONFIG)
    target, original = cube(codec,source,before,route)
    sidecar.seek(route['stock_offset'])
    original_pixels = sidecar.read(len(incoming))
    require(len(original_pixels) == len(incoming) and sha256(original_pixels).hexdigest() == route['stock_body_sha256']
            and incoming != original_pixels, 'The prepared Cubemap must edit its exact native source', 'source_changed')
    with stream_path.open('xb') as output:
        sealed_length = copy_sidecar(sidecar,output,route['sidecar_size'],route['sidecar_sha256'],check)
        offset = (sealed_length + 15) & ~15
        require(offset + len(incoming) <= LIMIT, 'The rebuilt Cubemap sidecar exceeds its reviewed size limit', 'limit')
        output.write(bytes(offset-sealed_length))
        require(output.write(incoming) == len(incoming), 'Could not append the prepared Cubemap', 'output')
    updated = original[:META_AT] + pack('<Q',offset) + original[META_AT+8:]
    with scene_path.open('xb') as output:
        codec.rebuild(source,before,{target.key: BytesIO(updated)},output,CONFIG)
    with scene_path.open('rb') as scenes, stream_path.open('rb') as data:
        after = codec.inspect(scenes,CONFIG)
        require(len(after.members) == len(before.members), 'Cubemap composition changed the native member count', 'readback')
        for old,new in zip(before.members,after.members,strict=True):
            check()
            require((old.key,old.state.path_id,old.state.class_id) == (new.key,new.state.path_id,new.state.class_id),
                    'Cubemap composition changed a native member identity', 'readback')
            if old.key == target.key:
                require(payload(codec,scenes,after,new) == updated,
                        'The rebuilt Cubemap metadata did not reopen', 'readback')
            else:
                require(old.size == new.size, 'An unrelated native member changed size', 'readback')
                initial = codec.blocks(source,before.state.data_offset + old.state.relative_offset,old.size)
                rebuilt = codec.blocks(scenes,after.state.data_offset + new.state.relative_offset,new.size)
                require(all(a == b for a,b in zip(initial,rebuilt,strict=True)),
                        'An unrelated native member changed during Cubemap composition', 'readback')
        sidecar.seek(0)
        while block := sidecar.read(BLOCK):
            check()
            require(data.read(len(block)) == block, 'The rebuilt sidecar changed already exported bytes', 'readback')
        require(data.read(offset-sealed_length) == bytes(offset-sealed_length) and data.read() == incoming,
                'The rebuilt sidecar did not preserve its approved HDR payload', 'readback')
    return offset
