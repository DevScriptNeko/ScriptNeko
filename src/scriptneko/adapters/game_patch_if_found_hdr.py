# SPDX-License-Identifier: GPL-3.0-only
"""Apply the reviewed If Found BC6H probes to their sealed native export."""
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from struct import pack, unpack_from
from tempfile import TemporaryDirectory

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream


PROFILE = ('profile_if_found_native:windows-steam-1041920-native-rgb-cubemap-v4', '1.3.0')
PROVIDER = 'vn_unity_container'
CODEC = PROVIDER + ':serialized'
CONFIG = {'variant':'serialized-v17-v21-v22-windows-little-v1', 'unity_version':'2019.3.13f1'}
PREFIX = 'scriptneko-if-found-hdr'
ASSET = 'iffound_Data/resources.assets'
STREAM = ASSET + '.resS'
STOCK = {
    ASSET:'034937c0b4a552445dfaa0c29062fe73e2845af75d53058e17f430557948a750',
    STREAM:'b106365388278a6b24b0880bf3c0f6021cbac8e295d716064fb120531c7c0ee9',
}
PROBES = {
    104:(4764968,'03b5592891212389f545c5764fea3a05b2e5ffcda56861a8cdac7839b8582804'),
    144:(9166568,'202f8c704d91e440e7d1d218625fb7dbf482162a5f3990a251362b2da5966121'),
}
PATHS = {f'{PREFIX}/reflection-{probe}.dds':probe for probe in PROBES}
OFFSET = 104
SIDE_BYTES = 15085908
LIMIT = 256*1024**2
HEADER = 148
BODY = 524288


def require(value, message, code='invalid'):
    if not value:
        raise GameAssetError(code,message)


def selections(profile, plan, extras):
    candidates = {row['path']:row for row in extras if row['path'].split('/',1)[0].casefold() == PREFIX}
    if not candidates:
        return {}
    require((profile.get('profile_id'),profile.get('version')) in (PROFILE,('profile_if_found_native:windows-steam-1041920-native-hdr-cubes-v5', '1.4.0'),('profile_if_found_native:windows-steam-1041920-polish-speaker-labels', '1.5.0')),
            'Prepared If Found HDR textures require their exact native project', 'lineage')
    pins = {row['name']:row['sha256'] for row in plan['files']
            if row['name'] == row['path'] and row['name'] in STOCK}
    require(pins == STOCK, 'The captured If Found native HDR pair differs from the qualified baseline', 'lineage')
    require(candidates.keys() == PATHS.keys() and all(row['size'] == HEADER+BODY for row in candidates.values()),
            'Supply both qualified If Found reflection DDS files in the prepared HDR directory')
    return {PATHS[path]:row for path,row in candidates.items()}


def dds(raw):
    require(len(raw) == HEADER+BODY and raw[:4] == b'DDS ' and raw[84:88] == b'DX10',
            'If Found probe requires a DX10 DDS')
    require(unpack_from('<I',raw,4) == (124,) and unpack_from('<II',raw,12) == (256,2048)
            and all(value in (0,1) for value in unpack_from('<II',raw,24))
            and unpack_from('<I',raw,76) == (32,) and unpack_from('<IIII',raw,128) == (95,3,0,1),
            'If Found probe requires one unsigned BC6H image of 2048 × 256 with one mip')
    return raw[HEADER:]


def digest(stream, expected, maximum, check):
    require(hash_stream(stream,maximum,checkpoint=check) == {key:expected[key] for key in ('size','sha256')},
            'If Found input changed before prepared HDR composition', 'source_changed')
    stream.seek(0)


def bind(stack, item):
    path = Path(item)
    return stack.enter_context(open_readonly(path.parent,path.name,prevent_changes=True,writable_parents=True))


def members(codec, source, index):
    chosen = {member.state.path_id:member for member in index.members
              if member.state.class_id == 28 and member.state.path_id in PROBES}
    require(chosen.keys() == PROBES.keys(), 'The two admitted If Found native probe records are required')
    result = {}
    for path,member in chosen.items():
        output = BytesIO()
        codec.read_member(source,index,member.key,output,CONFIG)
        result[path] = member.key,output.getvalue()
    return result


def append_probes(codec, source, sidecar, original_size, incoming, room, check):
    index = codec.inspect(source,CONFIG)
    native = members(codec,source,index)
    asset_path, stream_path = room/'resources.assets', room/'resources.assets.resS'
    rebuilt, replacements, positions = {}, {}, {}
    prefix = sha256()
    with stream_path.open('xb') as output:
        sidecar.seek(0)
        offset = 0
        while chunk := sidecar.read(1024**2):
            check()
            require(output.write(chunk) == len(chunk), 'Could not copy the If Found sidecar')
            if offset < SIDE_BYTES:
                prefix.update(chunk[:SIDE_BYTES-offset])
            offset += len(chunk)
        require(offset == original_size and offset >= SIDE_BYTES and prefix.hexdigest() == STOCK[STREAM],
                'If Found resource stream lost its observed stock prefix', 'conflict')
        for probe,(key,raw) in sorted(native.items()):
            start,pin = PROBES[probe]
            require(sha256(raw).hexdigest() == pin and unpack_from('<II',raw,OFFSET) == (start,BODY),
                    'An If Found probe has lost its original native metadata', 'conflict')
            sidecar.seek(start)
            require(incoming[probe] != sidecar.read(BODY), 'Both prepared If Found DDS inputs must change their source')
            output.write(bytes((-output.tell())%16))
            positions[probe] = output.tell()
            rebuilt[probe] = raw[:OFFSET]+pack('<I',positions[probe])+raw[OFFSET+4:]
            replacements[key] = BytesIO(rebuilt[probe])
            output.write(incoming[probe])
    with asset_path.open('xb') as output:
        codec.rebuild(source,index,replacements,output,CONFIG)
    with asset_path.open('rb') as archive, stream_path.open('rb') as side:
        fresh = codec.inspect(archive,CONFIG)
        require({probe:raw for probe,(_,raw) in members(codec,archive,fresh).items()} == rebuilt,
                'Reopened If Found probe metadata did not match', 'readback')
        sidecar.seek(0)
        while chunk := sidecar.read(1024**2):
            check()
            require(chunk == side.read(len(chunk)), 'Existing If Found resource bytes changed after composition', 'readback')
        for probe,offset in positions.items():
            side.seek(offset)
            require(side.read(BODY) == incoming[probe], 'Reopened If Found prepared HDR payload did not match','readback')
    return {ASSET:asset_path,STREAM:stream_path}


@contextmanager
def prepare_if_found_hdr(runtime, profile, plan, outputs, extras, release_root, check):
    selected = selections(profile,plan,extras)
    if not selected:
        yield outputs,extras
        return
    expected = {row['name']:row for row in outputs if row['name'] in STOCK}
    require(expected.keys() == STOCK.keys(), 'The If Found native resource pair was not exported', 'lineage')
    with TemporaryDirectory(dir=release_root,prefix='if-found-prepared-hdr-') as temp, ExitStack() as stack:
        incoming = {}
        for probe,item in selected.items():
            upload = bind(stack,item['source'])
            digest(upload,item,HEADER+BODY,check)
            incoming[probe] = dds(upload.read(HEADER+BODY))
        sources = {name:bind(stack,item['path']) for name,item in expected.items()}
        for name,stream in sources.items():
            digest(stream,expected[name],LIMIT,check)
        with runtime.plugins.operation(PROVIDER,invocation=_scope()) as plugin:
            codec = plugin.archive_codecs[CODEC]
            require(codec.version == '1.0.0', 'The qualified If Found native codec is unavailable','lineage')
            written = append_probes(codec,sources[ASSET],sources[STREAM],expected[STREAM]['size'],incoming,Path(temp),check)
        bound = {}
        for name,path in written.items():
            with path.open('rb') as stream:
                bound[name] = {**expected[name],'path':path,**hash_stream(stream,LIMIT,checkpoint=check)}
        yield [bound.get(row['name'],row) for row in outputs], [row for row in extras if row['path'] not in PATHS]
