# SPDX-License-Identifier: GPL-3.0-only
"""Compose the reviewed If Found DDS families into their captured native rows."""
from contextlib import ExitStack, contextmanager
from hashlib import sha256
from io import BytesIO
from tempfile import TemporaryDirectory
from pathlib import Path

from .game_patch_if_found_hdr import bind, digest, ASSET, STOCK, CODEC, PROVIDER, require
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_patches.reader import hash_stream

from struct import unpack_from

from .game_patch_if_found_hdr import CONFIG as INLINE_CONFIG


DDS_HEADER = 148
NATIVE_BYTES = 131232
INLINE_BYTES = 6 * 128**2 * 8
INLINE_OBJECTS = {
    430: (96, '0d53f63a69cc146aab4aa1881e589afe7931f91aebe3d681d3e788336e785add'),
    432: (92, 'bb93ef85a79cc854f635c8a3c26646c412642d71d47b32f6769dd629142934df'),
}


def read_dds(data):
    require(len(data)==DDS_HEADER+NATIVE_BYTES and data[:4]==b'DDS ', 'Expected a bounded DX10 BC6H Cubemap')
    header = unpack_from('<36I',data,4)
    require(header[0]==124 and header[1]&0xA1007==0xA1007 and header[2:7]==(128,128,16384,0,8)
            and header[18:21]==(32,4,int.from_bytes(b'DX10','little'))
            and header[26]&0x401008==0x401008 and header[27]&0xFE00==0xFE00 and header[31:35]==(95,3,4,1),
            'Use one unsigned BC6H 128 × 128 Cubemap with six faces and eight mip levels')
    return data[DDS_HEADER:]


def read_inline_dds(data):
    require(len(data)==DDS_HEADER+INLINE_BYTES and data[:4]==b'DDS ', 'Expected a bounded DX10 RGBAHalf Cubemap')
    header = unpack_from('<36I',data,4)
    require(header[0]==124 and header[1]&0x100F==0x100F and header[2:6]==(128,128,1024,0)
            and header[6] in (0,1) and header[18:21]==(32,4,int.from_bytes(b'DX10','little'))
            and header[26]&0x1008==0x1008 and header[27]&0xFE00==0xFE00 and header[31:35]==(10,3,4,1),
            'Use one R16G16B16A16_FLOAT 128 × 128 Cubemap with six faces and one mip level')
    return data[DDS_HEADER:]


def inline_objects(codec,source,index):
    targets = {m.state.path_id:m for m in index.members if m.state.class_id==89 and m.state.path_id in INLINE_OBJECTS}
    require(targets.keys()==INLINE_OBJECTS.keys(),'Expected the two native inline HDR Cubemap objects')
    for path,member in targets.items():
        first,pin = INLINE_OBJECTS[path]
        stop = first + INLINE_BYTES
        require(member.size==stop+88,'Unexpected inline HDR Cubemap record extent','conflict')
        output = BytesIO()
        codec.read_member(source,index,member.key,output,INLINE_CONFIG)
        raw = output.getvalue()
        require(unpack_from('<I',raw,first-4)==(INLINE_BYTES,) and sha256(raw[:first]+raw[stop:]).hexdigest()==pin,
                'Inline HDR Cubemap metadata differs from the reviewed record','conflict')
        yield path,member.key,raw,first,stop

NEW = ('profile_if_found_native:windows-steam-1041920-native-hdr-cubes-v5', '1.4.0')


PREFIX = 'scriptneko-if-found-cubes'
MAX_NATIVE = 64 * 1024**2
ROWS = {'level0': {'objects': [[1, 89, '031c189869ac59284f13e9cfc58f55e082d2b46bc3357b21014b0698757aae73'],
                        [9, 104, 'd68c501c2e126f26ed53f7c7da9b85ba267e11a80139949016e021bca9072734']],
            'scene': 'iffound_Data/level0',
            'scene_sha256': '1abd089081ee45319dab446ee58617cfdd3e62dda2a95e3684dc2c14e5bc9dfe',
            'sidecar': 'iffound_Data/level0.resS',
            'sidecar_sha256': '1875636ccd147ade47e8f1b9b6933750aefe749ce6e6ea00909f52eeeb988610'},
 'level1': {'objects': [[98, 89, '891d3aab555dc18265d4fcf7b0633a6f68a7440c92442aa1a2bc67ac10b3b73d'],
                        [567, 104, '56d9dd71c8a65e94e385c1ee49b698c4840fd246333589005dc63abc294dae97']],
            'scene': 'iffound_Data/level1',
            'scene_sha256': 'd4a9f33d39c8e2d131ceae3bf02d57d0b3be3337a437090db86fe584a628cb3e',
            'sidecar': 'iffound_Data/level1.resS',
            'sidecar_sha256': '1875636ccd147ade47e8f1b9b6933750aefe749ce6e6ea00909f52eeeb988610'},
 'level13': {'objects': [[66, 89, 'a2ada23890361803aeccd5698d3efd8fa9458ae231ce161361c37b13d82dc091'],
                         [395, 104, '928a3d698ad4df0c6802f66b1950b1620a0269fec653fb0cec8433823910e737']],
             'scene': 'iffound_Data/level13',
             'scene_sha256': 'd222d3463cee74a14cf24731949adde6569d3c00d10a4007f6945edadc354e8a',
             'sidecar': 'iffound_Data/level13.resS',
             'sidecar_sha256': '1875636ccd147ade47e8f1b9b6933750aefe749ce6e6ea00909f52eeeb988610'},
 'level14': {'objects': [[256, 89, 'e069ce4171d1f4ddbafb8eb1f34c2d55932f91b546d77f2405282e5909af712f'],
                         [1427, 104, '7099a2faedcd73ae8d238d609c2001236592ad86bd3cb3003f5aa8c9c3934d2e']],
             'scene': 'iffound_Data/level14',
             'scene_sha256': 'daf8a0b7cddab02da85827d2d9d74aa5db8d697e39bf42d2065a8a29e7e33b43',
             'sidecar': 'iffound_Data/level14.resS',
             'sidecar_sha256': '1875636ccd147ade47e8f1b9b6933750aefe749ce6e6ea00909f52eeeb988610'},
 'level16': {'objects': [[376, 89, '4b7f1ecd782f23d7290aa21ff1fc1b4d3ee30ae19a8e46984f4f347065bb339a'],
                         [1948, 104, '8e22f5b0742ff6d8c6b7772525568c6283fb0720b5d788ae67500779586ba53a']],
             'scene': 'iffound_Data/level16',
             'scene_sha256': 'ac742266546138ab695ac36ffeb8f81bbcb57c3d6603c17964bce1427324616a',
             'sidecar': 'iffound_Data/level16.resS',
             'sidecar_sha256': '1875636ccd147ade47e8f1b9b6933750aefe749ce6e6ea00909f52eeeb988610'},
 'level17': {'objects': [[527, 89, '47de497b39120f0a1471b70577d157ddb4049cdbcfd1e9ba812cec531eed8571'],
                         [2858, 104, '67c21a4d499a883909be321ac8f5f072edb88a4582f06e5cbea76a07b4aaf3a9']],
             'scene': 'iffound_Data/level17',
             'scene_sha256': '93453fcbb47e24a4bb1bcfa9f8aa0205b0e7751373e88cd7c9b66ac78a8ff834',
             'sidecar': 'iffound_Data/level17.resS',
             'sidecar_sha256': '1875636ccd147ade47e8f1b9b6933750aefe749ce6e6ea00909f52eeeb988610'},
 'level18': {'objects': [[292, 89, '0eae53cffb7a1e94cd6b877c4169d95e7acde2f8acf7c3bd74231e0edd1fdeef'],
                         [2007, 104, '7486e2372edd86854bb0bdf4cd2501932588afa8b9b21880cf8a332248d075b6']],
             'scene': 'iffound_Data/level18',
             'scene_sha256': '5aa60cede07efb3a46afba0b2d7e400468b46547d9ea903e3c0f0bf038dd87db',
             'sidecar': 'iffound_Data/level18.resS',
             'sidecar_sha256': '1875636ccd147ade47e8f1b9b6933750aefe749ce6e6ea00909f52eeeb988610'},
 'level21': {'objects': [[170, 89, 'faf37885713f0198f93d5f653a9553245e54eeebcac51161bf07392c6a25431b'],
                         [795, 104, '26cd4ce78cd90fa6375bf170bb5c44e1cdec4bd36d08e6b65eec4741b9e65988']],
             'scene': 'iffound_Data/level21',
             'scene_sha256': 'e257a3bf664c939ccad95621fa720d2c4eea749852d304f194c4aea94f82b2e0',
             'sidecar': 'iffound_Data/level21.resS',
             'sidecar_sha256': '1875636ccd147ade47e8f1b9b6933750aefe749ce6e6ea00909f52eeeb988610'},
 'level22': {'objects': [[8, 89, 'cfe49d87eca6573d5479493956dce558a252d3ce04cb8193095e65166524bada'],
                         [51, 104, '555d18371b030fbe2f74916bba75b6cc897c0ebba2013eb9a64226ed3ebe5cdd']],
             'scene': 'iffound_Data/level22',
             'scene_sha256': '31f443b35823847fbed43da0420c2b68b706c404b07b3dd6ffb8baf845ea1f6e',
             'sidecar': 'iffound_Data/level22.resS',
             'sidecar_sha256': '1875636ccd147ade47e8f1b9b6933750aefe749ce6e6ea00909f52eeeb988610'},
 'level3': {'objects': [[139, 89, '720cb5af2852be3ea99a0595b23990576ca6d05cf6482d591095f9fba134b5b4'],
                        [844, 104, 'e19c288d157226fddc119887a2d3f54d4dfcf8781ce1c0f1ba8c128e80fdf352']],
            'scene': 'iffound_Data/level3',
            'scene_sha256': 'c4e57a46cc4c5833ee2f451dceff73e3e35e8d121dc394c67d21295d68925530',
            'sidecar': 'iffound_Data/level3.resS',
            'sidecar_sha256': '1875636ccd147ade47e8f1b9b6933750aefe749ce6e6ea00909f52eeeb988610'},
 'level4': {'objects': [[16, 89, '9a846a1e4dae0dc09a5cdbebcaa1757f9b94eb69798449d58bd8e8d385cf7b38'],
                        [110, 104, '330094d51509a4df6d1a0936152b11fa235c8c43fdf5fe4c825039766844d049']],
            'scene': 'iffound_Data/level4',
            'scene_sha256': '2823ed16414520b414405fdaf59dd3a46225a0b63fe60915fd87b002f9628db1',
            'sidecar': 'iffound_Data/level4.resS',
            'sidecar_sha256': '1875636ccd147ade47e8f1b9b6933750aefe749ce6e6ea00909f52eeeb988610'},
 'level5': {'objects': [[248, 89, '6992b51ff7c51cf658bdde406e65f201986c407c751b928c4243855b60bec5ac'],
                        [1654, 104, 'c0d01b1e20da29fda5680900aa1fbec59d8375355fb7a36e21f2b4ea1d95c8fb']],
            'scene': 'iffound_Data/level5',
            'scene_sha256': '6460377a472421afd6f05b6fb847913388e2a2f3a9a94bc9be7a1c0ba0e431c9',
            'sidecar': 'iffound_Data/level5.resS',
            'sidecar_sha256': '1875636ccd147ade47e8f1b9b6933750aefe749ce6e6ea00909f52eeeb988610'},
 'level7': {'objects': [[135, 89, '4b6e46e00ab31766b99c50fee01263f5636bf5d000e6a49f22faa883601db486'],
                        [762, 104, 'c56b356934367a3922e3cf668496f9cee9725c1a601e5a7374cbcb48e644bbb2']],
            'scene': 'iffound_Data/level7',
            'scene_sha256': '14c759d2b35973ffba2e891e84837c2a556895d8a42375a4f4442bde8a5ffa8c',
            'sidecar': 'iffound_Data/level7.resS',
            'sidecar_sha256': '1875636ccd147ade47e8f1b9b6933750aefe749ce6e6ea00909f52eeeb988610'},
 'level8': {'objects': [[65, 89, 'd20e30067d033867b3d81541b5b388b900bb927a6a24ac7e8d22973e73285bae'],
                        [373, 104, '623117ae79c5f31ac6aab3075417933b6550ab699733f727b2e12e41711abba9']],
            'scene': 'iffound_Data/level8',
            'scene_sha256': 'a05186a12184719590fe54e930c322764e8bf216c61d50a32efb949e18a023a5',
            'sidecar': 'iffound_Data/level8.resS',
            'sidecar_sha256': '1875636ccd147ade47e8f1b9b6933750aefe749ce6e6ea00909f52eeeb988610'},
 'level9': {'objects': [[285, 89, '4271a2f7e142202b5b9ddf2a4b31d73e3a714a9f6728f10b6663a0fddb5b98da'],
                        [1572, 104, '05938382974a6e56e26374d87d8b277f1173066ce448bd6988cdd50c1de89ec1']],
            'scene': 'iffound_Data/level9',
            'scene_sha256': '2151af7182f4cc673c5e6c584815155c9a709f1fc03177e08f3d64cc7ea3fa7f',
            'sidecar': 'iffound_Data/level9.resS',
            'sidecar_sha256': '1875636ccd147ade47e8f1b9b6933750aefe749ce6e6ea00909f52eeeb988610'}}


def names(rows):
    return {f'{PREFIX}/{level}.dds':level for level in rows} | {
        f'{PREFIX}/inline-{target}.dds':target for target in INLINE_OBJECTS
    }


def protected_objects(codec,stream,expected):
    index = codec.inspect(stream,INLINE_CONFIG)
    selected = {m.state.path_id:m for m in index.members if m.state.path_id in {row[0] for row in expected}}
    actual = []
    for path,member in sorted(selected.items()):
        raw = BytesIO(); codec.read_member(stream,index,member.key,raw,INLINE_CONFIG)
        actual.append([path,member.state.class_id,sha256(raw.getvalue()).hexdigest()])
    require(actual==expected,'If Found skybox reference or Cubemap metadata differs from the captured native scene','conflict')


def update_inline(codec,source,output,incoming):
    index = codec.inspect(source,INLINE_CONFIG)
    originals = {path:(key,data,first,last) for path,key,data,first,last in inline_objects(codec,source,index)}
    replacements, expected = {},{}
    for path,(key,data,first,last) in originals.items():
        new = incoming.get(path)
        if new is None:
            expected[path]=data
            continue
        require(new!=data[first:last],'Prepared inline cube must change its captured pixels')
        expected[path]=data[:first]+new+data[last:]
        replacements[key]=BytesIO(expected[path])
    with output.open('xb') as target:
        codec.rebuild(source,index,replacements,target,INLINE_CONFIG)
    with output.open('rb') as reopened:
        fresh = codec.inspect(reopened,INLINE_CONFIG)
        require({path:raw for path,_,raw,_,_ in inline_objects(codec,reopened,fresh)}==expected,
                'Prepared inline cube did not survive native readback','readback')


@contextmanager
def prepare_all_cubes(runtime,profile,plan,outputs,extras,release_root,check):
    items = {row['path']:row for row in extras if row['path'].split('/',1)[0].casefold()==PREFIX}
    if not items:
        yield outputs,extras
        return
    require((profile.get('profile_id'),profile.get('version')) in (NEW,('profile_if_found_native:windows-steam-1041920-polish-speaker-labels', '1.5.0')),
            'Choose the exact If Found HDR Cubemap profile','lineage')
    inventory = names(ROWS)
    require(items.keys() <= inventory.keys(),'Choose recognized If Found Cubemap DDS paths')
    pins = {r['name']:r['sha256'] for r in plan['files'] if r['name']==r['path']}
    managed = {r['name']:r for r in outputs}
    with TemporaryDirectory(dir=release_root,prefix='iffound-cubes-') as t, ExitStack() as stack:
        room = Path(t)
        incoming, updated = {},{}
        for path,item in items.items():
            label = inventory[path]
            extent = DDS_HEADER + (INLINE_BYTES if isinstance(label,int) else NATIVE_BYTES)
            require(item['size']==extent,'Prepared If Found Cubemap has the wrong byte extent')
            native = bind(stack,item['source'])
            digest(native,item,extent,check)
            raw = native.read(extent)
            try:
                incoming[label] = (read_inline_dds if isinstance(label,int) else read_dds)(raw)
            except ValueError as error:
                raise GameAssetError('invalid','Prepared If Found DDS failed native image layout validation') from error
        with runtime.plugins.operation(PROVIDER,invocation=_scope()) as provider:
            codec = provider.archive_codecs[CODEC]
            for label,edited in ((k,v) for k,v in incoming.items() if isinstance(k,str)):
                info = ROWS[label]
                sidecar, scene = (info[key] for key in ('sidecar','scene'))
                require(pins.get(sidecar)==info['sidecar_sha256'] and pins.get(scene)==info['scene_sha256'],
                        'Prepared skybox requires both captured If Found scene carriers','lineage')
                require(sidecar in managed and scene in managed,'If Found scene output is missing','lineage')
                original = managed[sidecar]
                require(original['sha256']==pins[sidecar] and original['size']==NATIVE_BYTES,
                        'Prepared skybox would replace a different exported sidecar','conflict')
                require(sha256(edited).hexdigest()!=pins[sidecar], 'Prepared skybox must change its source pixels')
                stream = bind(stack,managed[scene]['path'])
                digest(stream,managed[scene],MAX_NATIVE,check)
                protected_objects(codec,stream,info['objects'])
                dest = room/f'{label}.resS'
                dest.write_bytes(edited)
                updated[sidecar]=dest
            inline = {k:v for k,v in incoming.items() if isinstance(k,int)}
            if inline:
                require(pins.get(ASSET)==STOCK[ASSET],'Prepared inline cubes require the exact captured carrier','lineage')
                original = bind(stack,managed[ASSET]['path'])
                digest(original,managed[ASSET],MAX_NATIVE,check)
                dest = room/'resources.assets'
                try:
                    update_inline(codec,original,dest,inline)
                except ValueError as error:
                    raise GameAssetError('conflict','If Found inline cube metadata failed native validation') from error
                updated[ASSET]=dest
        result = {}
        for name,output in updated.items():
            with output.open('rb') as stream:
                result[name] = {**managed[name],'path':output,**hash_stream(stream,MAX_NATIVE,checkpoint=check)}
        yield [result.get(row['name'],row) for row in outputs], [row for row in extras if row['path'] not in items]
