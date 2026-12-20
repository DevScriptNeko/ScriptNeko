# SPDX-License-Identifier: GPL-3.0-only
"""Exact local Silver Case Unity 5.4 material cubemap packages."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import PurePosixPath
from struct import pack, pack_into, unpack_from

from plugins.vn_unity_container.freeze import configuration, mapping
from plugins.vn_unity_container.grasshopper_native import GrasshopperScenePackage, fail
from plugins.vn_unity_container.texture import Layout
from plugins.vn_unity_container.texture_package import TextureRecord
from scriptneko.sdk import ArchiveIndex, ArchiveMember

from .cubemap_images import MARKER, VARIANT as IMAGE_VARIANT, views


PACKAGE = 'vn_silver_case_cubemap:silver-unity54-material-scenes'
VARIANT = 'silver-unity54-stock-material-cubemap-scenes-v1'
UNITY = '5.4.1p4'
DATA = 'TheSilverCase_Data/'

# Stock file pairs from the exact 476650 installed census. Each pair is ordered
# (SerializedFile, resS). These pins contain no original asset bytes.
STOCK = {
    'sharedassets104.assets':
        ('9185ddfe8506a368ad7ba9c8d6bbb6d136b6fbbf07fad9827d3b8438b2d9da4b',
         '26ebf3350e9fdc58f20dfa4f1b38a9d4754b814b474d44336a79746e8bc8c49c'),
    'sharedassets134.assets':
        ('a199ee79ce9ea52ea7122b70e2e8dd233315b20c77a2af591c42b3431ec7deab',
         '2f4f4fac7875af28d907c8e575e1c51b515fc28dd9bd820a5af088f4f4add7cc'),
    'sharedassets144.assets':
        ('c11b2ae35b457df8b850640833da7d0f34560beb9e8232e3d3e79cc5f9711bbf',
         'b67f06461e94599266841a9da3fdb5b341fd563c52ba683a8aaab8b0e1ec559f'),
    'sharedassets149.assets':
        ('cbb304f10f3abecb3f831f611146eac662abc54d73581b1da6aa04facdc2bf43',
         '7da2daebfa4bf88cd570d13e20edbcc5d101adde4f513d9cebb6a041c375b640'),
    'sharedassets150.assets':
        ('864916e40d7d57e0c3377656636e1d0bc7ab7a2a7f585964502e089afc25ef99',
         '07eaf696d8e13d4fb536172fb89888470669a99bc12fd3af53047e2e9a35a554'),
    'sharedassets151.assets':
        ('9c886fe5ab7127d1baa56724c9254caad14daf40e56eeca04b881f679fb8c8ad',
         '51fb68ffb4276f97b1fe2ce26def77c149b470d3fe6ba26c1120c09d21c4244c'),
    'sharedassets152.assets':
        ('b489217e9351381e7595ea558ceaa4f9efedbe2d8c053528ef9133aaa26c04ee',
         '48ff4571e476b1785bf4d0c7d0d7d58a0920adc441c764becc9e0bc661b528fa'),
    'sharedassets160.assets':
        ('1b0dbf302a018021d684d3b3f2ed10c6f6e99c91f18a5975c339a2760c4ee4e0',
         'f89a508bdfb99b0bad6b7419aad411b21305ed2a74feac8801ff6147ccfc02ef'),
    'sharedassets193.assets':
        ('39cf44307f5ab2ad74d02cf24c380a4a47a08514032c43a868fd87d180801887',
         '2ff39699a6a6f03e67849e5cc61cb70829b45c61e73fa4ad1a08469a1e81cdc6'),
    'sharedassets42.assets':
        ('06b291fc9e7c0cc971ca04f3b4f642bf3c24c8cb27d55fc1501fd53ef1731964',
         'efc57426fce15db0447fe6fc522e6c92c1ed0e505f260c6fd0e3d54d42e14f7c'),
    'sharedassets51.assets':
        ('1e88758e038600c9e66d4257633c398956a8d0489253deec35b88655a223423a',
         '835c4fad693717128b614bec39dcb3fef1c4cd875a46de80d706dbb8938d74c9'),
    'sharedassets52.assets':
        ('bbb8d6adfe9d54a787951cc225f2364db016394e86f5bae81e113b6342b0ee6f',
         'dc1baf77d6f347bf82ecee3159196ca606a5eca9777473b9f6fdeae52bae7af9'),
    'sharedassets67.assets':
        ('760c5b54ba98b169be6cb2666a3ac62380b6508917da2136f0b8185cac0874b3',
         'cc731f9aff0e13d8d1259f7f94607464148d76e4a39aa48339f0721cdfb7bfb4'),
    'sharedassets68.assets':
        ('cf97067f4ff000a008eb6ad9687b8deca0499f626f4340e0e3403da7813f3a93',
         'f5f2c2ab1fb2de769d6be729f717bf972f10962802ef3ceb047d82185d1436ff'),
    'sharedassets70.assets':
        ('bdd3b84c6fd82ea5cdf414ec2f32a76af80235658940b172ef7ba4ee0e75dd41',
         '2ee561af459cb776e4dd43b9a768b64f289bb4af3dafa4f0f2002307ec07d784'),
    'sharedassets72.assets':
        ('c49360847c22e2f940013c91923ba457161835787f92b6d52cb69b2f04cd1167',
         '01fab0c336b7c66529f05d02b7d11335c27cf954b14621f956c3eb334c736b3d'),
    'sharedassets74.assets':
        ('2bc6021020889c0ce3e6bc1634d34e7fb004822469d47e87e90a9a875f14b5dc',
         '2b85796a8375f88edac15c8752e63d27e9451aba27a04b601ed6b12839e391cd'),
    'sharedassets82.assets':
        ('1d5558b4063451415f56a1e598016d335c1e1f50c298131a19389f86229984c1',
         '04a35a1382418f0fb386a494d427c8d6abd328697ab88b9b560f4e8eef6fb145'),
}


@dataclass(frozen=True)
class Cube:
    path_id: int
    object_size: int
    width: int
    mips: int
    format: int
    offset: int
    length: int
    descriptor_sha256: str
    payload_sha256: str

    @property
    def image_config(self):
        return {'variant': IMAGE_VARIANT, 'side': self.width, 'mips': self.mips, 'format': self.format}

    @property
    def offset_field(self):
        return self.object_size - 116

    @property
    def member_name(self):
        return f'class-89/path-p{self.path_id}.silver-cubemap'


# Only material-linked and RenderSettings skybox artwork is editable. Reflection
# probes, baked lighting and unconfirmed native consumers remain opaque.
CUBES = {
    'sharedassets104.assets': (
        Cube(254, 200, 512, 10, 3, 26564312, 6291450,
             'f4102774bde81bf0ea103b8c45395bc9b8c6770fc2b59620d8590f4fd8c0f0a2',
             'eb10755f972c26c6f73c802ce733cb633077648ef7ab3eca00fae039c2f2755c'),
    ),
    'sharedassets134.assets': (
        Cube(146, 192, 1024, 11, 10, 47012144, 4194384,
             'afe08873b2386a4d4d110865db679b962141c6b53f23f0cc6a04413e0b05a393',
             'eef7c9077ee02c7ccf1bd7a77b08ce02aab3e7684d054c3c4064fde6d067e596'),
    ),
    'sharedassets144.assets': (
        Cube(166, 196, 128, 1, 5, 34953200, 393216,
             '7200770a6bd6cbbc7dbf0dba069eaecce384b2f5417e4f81cf248fe3f6ae6259',
             'f5de08612aa051d7c9a3de99a14438a5df97ba24317236e4b4983ea86621b7ce'),
    ),
    'sharedassets149.assets': (
        Cube(326, 188, 512, 10, 10, 61692408, 1048656,
             '6033e59b530e8ea15051bcf25f67882cec12b5ee2727a36a38ad584a73fd58a0',
             '944e6f2abf75bd123455a1a0fbc6c16cb8823108c630e9faa904bd967ff5bdd2'),
    ),
    'sharedassets150.assets': (
        Cube(8, 188, 512, 10, 10, 1398128, 1048656,
             'd0f16babb194df608f46f8f56e3443d7bdde4e4053259fc3846b7add055619ad',
             '3919bc41ba2cef1eeaf5b99fb32c2293dc429c9d996df100b144d469e343406c'),
    ),
    'sharedassets151.assets': (
        Cube(3, 188, 512, 10, 10, 0, 1048656,
             '9430841f2267d8e6bc99c05c880e9665ae150f75102dfdf7deb7a989c36eaf36',
             '51fb68ffb4276f97b1fe2ce26def77c149b470d3fe6ba26c1120c09d21c4244c'),
    ),
    'sharedassets152.assets': (
        Cube(4, 188, 512, 10, 10, 0, 1048656,
             '3fdcf2a55d3a8d55e85886912c924af1a4cae09d45e480a9cf290f8ee53c5c33',
             '48ff4571e476b1785bf4d0c7d0d7d58a0920adc441c764becc9e0bc661b528fa'),
    ),
    'sharedassets160.assets': (
        Cube(82, 188, 512, 10, 10, 37749496, 1048656,
             '1432ede97b3851a04fc1e1c9ce5163e0daa373f29eae601404d19ef64a1670f1',
             'b888f37fa8a7f41e037808ecf573fb9b1eac29421458d348d7f103818e1aa1b6'),
    ),
    'sharedassets193.assets': (
        Cube(140, 196, 1024, 11, 10, 15773504, 4194384,
             '500b896ffdc8a6e67297921e178ebc303e8ea1f5d666710ef5fb08345e4cf1eb',
             'd92c6f363dd2c7b5b0f9d6986a9274f2d7344e45333625ddce463f8a22182839'),
    ),
    'sharedassets42.assets': (
        Cube(115, 192, 128, 1, 5, 30223912, 393216,
             '315321af68202c5bce23b538acbf79b122e5c1aef21f5d726bbebe8489b6c40a',
             '12d23ad2f0114acfdf5aff7f86b25b3a02527e767b31d5694ca9356a07e117dd'),
    ),
    'sharedassets51.assets': (
        Cube(254, 192, 128, 1, 5, 84030440, 393216,
             '659005fb0cf1c8d63ad0f0b0557bf1274a4c2f216fff38b379c01b5c093d832d',
             '41497156ddfbbfac50ec1846f75a8b019b5cbb554da4c96efbd188256384353f'),
    ),
    'sharedassets52.assets': (
        Cube(167, 192, 64, 1, 5, 33381032, 98304,
             '946574d006da4a9e9d34c4fa78539ed135f74965051080783714058ecfc5996b',
             '3031f0b890c3447dcef73365f0a4357abde2fb05214542b0c173962f82f1c390'),
        Cube(168, 192, 128, 1, 5, 33479336, 393216,
             'b8ff30c78e3b7799067e3cf9d1aaef8529bcf99af11d25fb910e3bced8942c35',
             '2cb0aed663b7b8c0d69068db680e39c919c7ac62603a2e2fec90418652345872'),
    ),
    'sharedassets67.assets': (
        Cube(95, 196, 256, 9, 5, 21452928, 2097144,
             '4110d4f2cfe6b51b2867ef74739c152a979efa55ec2dcfc7c5e3fa7e4817c1dd',
             'f0bdf9eb0cb60792fa162efd6d1842dbd334df876078a7614ec24a0e4d3c1a58'),
    ),
    'sharedassets68.assets': (
        Cube(192, 192, 1024, 11, 12, 44914912, 8388768,
             '8070829ee0d0a2ff2ff5bba24419c49137d68ae057c3c22160944e215f2c5397',
             '176b997dc799ec84ba63b178e393cd30fea3e495115ef4f46a165ff0fd170445'),
    ),
    'sharedassets70.assets': (
        Cube(324, 192, 512, 10, 10, 30584080, 1048656,
             '3fb05393a47a410698052e52d5b0cc18d2cb2cb4d55b00cad5a96ed120c6e848',
             '2d7346214beae14432655656128e4932a925aa60c0932fdef42f8a2b96e1d1af'),
    ),
    'sharedassets72.assets': (
        Cube(123, 196, 512, 10, 5, 13676248, 8388600,
             '067dd3371f7e2cbfe3e7fb68dbaef1771a7ee8c0a54c1f81ab393c0dbe5a5ad0',
             '441320e484c759844f3ec8aed494c2d9c42f7b39d7b6bff96e14140906bdc614'),
    ),
    'sharedassets74.assets': (
        Cube(157, 200, 64, 1, 5, 25735176, 98304,
             'e3d18df61b77c00e556ed0f5954e1dd855cac7808742863579157c7060b1e29b',
             '0786ccdbe89a128ac815c46235af19e3de09caeb37c5856fa81bfbb96d922205'),
    ),
    'sharedassets82.assets': (
        Cube(55, 200, 512, 10, 10, 28661624, 1048656,
             '6650c672535dd2bc5038f45872d948d875600c8993f220ab75c9064b526e0224',
             '9bb19456324cd5d018ddc64d907a312f8c20857d075e1f1d9028803c046aed19'),
    ),
}



# Original native table offsets are used only to reverse a canonical appended
# afterimage back to the exact stock fingerprint during export readback.
STOCK_EXTENTS = {
    'sharedassets104.assets': (1740052, 32855764, {254: 1658624}),
    'sharedassets134.assets': (5738492, 51206528, {146: 5510568}),
    'sharedassets144.assets': (1087156, 35346416, {166: 1081792}),
    'sharedassets149.assets': (1252664, 62741064, {326: 1237480}),
    'sharedassets150.assets': (12116, 2446784, {8: 7832}),
    'sharedassets151.assets': (9148, 1048656, {3: 4864}),
    'sharedassets152.assets': (9988, 1048656, {4: 5704}),
    'sharedassets160.assets': (1309972, 38798152, {82: 1286448}),
    'sharedassets193.assets': (831072, 20099120, {140: 809816}),
    'sharedassets42.assets': (1034008, 30617128, {115: 1029720}),
    'sharedassets51.assets': (2358872, 84423656, {254: 2348048}),
    'sharedassets52.assets': (929984, 33872552, {167: 924272, 168: 924464}),
    'sharedassets67.assets': (509608, 23550072, {95: 432248}),
    'sharedassets68.assets': (1471256, 53303680, {192: 1465128}),
    'sharedassets70.assets': (1708528, 31632736, {324: 1622440}),
    'sharedassets72.assets': (1689272, 22064848, {123: 1532824}),
    'sharedassets74.assets': (1444560, 25833480, {157: 1439208}),
    'sharedassets82.assets': (135544, 29710280, {55: 131248}),
}

def scene_config(filename):
    asset = DATA + filename
    return {'variant': VARIANT, 'unity_version': UNITY, 'asset_file': asset,
            'resource_files': (asset + '.resS',), 'text_members': ()}


class SilverMaterialScenePackage(GrasshopperScenePackage):
    codec_id = PACKAGE
    variant = VARIANT

    @classmethod
    def validate_config(cls, config):
        super().validate_config(config)
        asset = config['asset_file']
        filename = PurePosixPath(asset).name
        if asset != DATA + filename or filename not in CUBES:
            fail('config', 'Select a verified Silver Case material cubemap carrier')

    def digest_range(self, source, start, count, digest=None):
        witness = digest if digest is not None else sha256()
        for block in self.serialized.blocks(source, start, count):
            witness.update(block)
        return witness.hexdigest()

    def verify_afterimage(self, sources, base, filename, asset, resource, files, relocated):
        stock_asset, stock_side, relative = STOCK_EXTENTS[filename]
        if (not relocated or files[asset][0] <= stock_asset or files[resource][0] <= stock_side
                or files[asset][0] > stock_asset + 1024
                or files[resource][0] > stock_side + sum(cube.length + 3 for cube in CUBES[filename])):
            fail('lineage', 'Silver Case export does not have a canonical bounded append')
        native = base.state.asset_index.state
        prefix = bytearray(native.prefix)
        pack_into('>I', prefix, 4, stock_asset)
        asset_end, side_end = stock_asset, stock_side
        for cube, record, _ in sorted(relocated, key=lambda row: row[1].relative_offset):
            body_start = native.data_offset + record.relative_offset
            asset_gap = body_start - asset_end
            if (not 0 <= asset_gap <= 7 or record.relative_offset % 8
                    or any(self.serialized.read(sources[asset], asset_end, asset_gap))):
                fail('lineage', 'Silver Case export has noncanonical native append offsets or padding')
            pack_into('<I', prefix, record.offset_field, relative[cube.path_id])
            asset_end = body_start + record.size
        for cube, _, offset in sorted(relocated, key=lambda row: row[2]):
            side_gap = offset - side_end
            if (not 0 <= side_gap <= 3 or offset % 4
                    or any(self.serialized.read(sources[resource], side_end, side_gap))):
                fail('lineage', 'Silver Case export has noncanonical resource append offsets or padding')
            side_end = offset + cube.length
        if (asset_end != files[asset][0] or side_end != files[resource][0]
                or self.digest_range(sources[asset], native.data_offset, stock_asset - native.data_offset,
                                     sha256(prefix)) != STOCK[filename][0]
                or self.digest_range(sources[resource], 0, stock_side) != STOCK[filename][1]):
            fail('lineage', 'Silver Case export did not preserve the verified original stock prefixes')

    def inspect(self, sources, config, *, context):
        try:
            config = configuration(config)
            sources = mapping(sources, 2)
        except ValueError as error:
            fail('mapping', f'Cubemap source selection cannot be captured: {error}')
        base = super().inspect(sources, config, context=context)
        asset = config['asset_file']
        resource, = config['resource_files']
        filename, sidecar = PurePosixPath(asset).name, PurePosixPath(resource).name
        files = {name: (size, digest.hex()) for name, size, digest in base.state.files}
        exact_stock = (files[asset][1], files[resource][1]) == STOCK[filename]
        stock_asset, stock_side, relative = STOCK_EXTENTS[filename]
        if not exact_stock and (files[asset][0] <= stock_asset or files[resource][0] <= stock_side):
            fail('lineage', 'Silver Case source is neither exact stock nor a canonical append export')

        native = base.state.asset_index
        records = {member.state.path_id: member for member in native.members}
        added, relocated = [], []
        for cube in CUBES[filename]:
            member = records.get(cube.path_id)
            if member is None or member.state.class_id != 89 or member.size != cube.object_size:
                fail('lineage', 'Silver Case material cubemap object identity differs from the verified stock')
            start = native.state.data_offset + member.state.relative_offset
            descriptor = self.serialized.read(sources[asset], start, member.size)
            path = sidecar.encode('ascii')
            offset, = unpack_from('<I', descriptor, cube.offset_field)
            canonical = (descriptor[:cube.offset_field] + pack('<I', cube.offset)
                         + descriptor[cube.offset_field + 4:])
            fields = pack('<II', cube.length, len(path)) + path
            if sha256(canonical).hexdigest() != cube.descriptor_sha256 or not descriptor[cube.offset_field + 4:].startswith(fields):
                fail('lineage', 'Silver Case material cubemap descriptor or resource path differs')

            _, last_offset, last_size, _ = tuple(views(cube.image_config))[-1]
            if last_offset + last_size != len(MARKER) + cube.length or offset > files[resource][0] - cube.length:
                fail('bounds', 'Silver Case material cubemap exceeds its known face and mip geometry')
            if exact_stock or member.state.relative_offset == relative[cube.path_id]:
                if offset != cube.offset or self.digest_range(sources[resource], offset, cube.length) != cube.payload_sha256:
                    fail('lineage', 'Silver Case cubemap stream does not match the confirmed stock extent')
            elif start >= stock_asset and offset >= stock_side:
                relocated.append((cube, member.state, offset))
            else:
                fail('lineage', 'Silver Case cubemap is outside its original or appended range')
            layout = Layout(UNITY, cube.member_name, cube.width, cube.width, cube.format, cube.mips,
                            cube.length, cube.offset_field, offset, sidecar, member.size,
                            descriptor[:cube.offset_field])
            record = TextureRecord(member.key, layout, resource, offset, MARKER, b'')
            added.append(ArchiveMember(member.key, cube.member_name, len(MARKER) + cube.length, record))
        if not exact_stock:
            self.verify_afterimage(sources, base, filename, asset, resource, files, relocated)
        return ArchiveIndex(self.codec_id, (*base.members, *added), base.state)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        fresh = self.checked(sources, index, config, context)
        asset, resource = config['asset_file'], config['resource_files'][0]
        files = {name: digest.hex() for name, _, digest in fresh.state.files}
        if (files[asset], files[resource]) != STOCK[PurePosixPath(asset).name]:
            fail('lineage', 'Silver Case cubemap rebuilding requires exact original stock files')
        super().rebuild(sources, fresh, replacements, outputs, config, context=context)
