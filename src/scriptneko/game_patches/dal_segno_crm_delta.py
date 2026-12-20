# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative patch transport for exactly the shared Dal Segno CRM sources."""

from hashlib import sha256
import json

from plugins.vn_circus_crx.dal_segno_crm_archive import SpriteArchive
from plugins.vn_circus_crx.dal_segno_crm_image import decode_native, setup_image
from plugins.vn_circus_crx.ending_pck import read
from plugins.vn_dal_segno_shared_crm.alias_archive import LEGACY, graph_pin, normalized
from scriptneko.game_patches import delta_shifted_xor
from scriptneko.game_patches.delta import BLOCK
from scriptneko.game_patches.errors import PatchError
from scriptneko.sdk import GameAssetError


PROFILE = ('vn_dal_segno_base_crm:en-native-shared-base-sprites', '1.5.0')
CODEC = 'vn_dal_segno_base_crm:shared-base-archive'
VARIANT = 'dal-segno-crxb-shared-base-raster-v1'

# The publisher fills this roster from the independently verified stock archives.
STOCK = {'AdvData/GRP/BST/am_a.CRM': ('8ca13352e2ec4f497d1e0addab4999d91ed248b6f52b15ce7d025d07c579dd18',
                              '5810111104c33b90b35b4c0ca2c4f5c16541eb8c9b84c33e0a48eaa4927ceb8a'),
 'AdvData/GRP/BST/am_b.CRM': ('3f8aa53a3499dab03dc2b46940fdb4669b6e0b7c5660a39d7357f6768d3d5b8c',
                              'a9efd9c46a36b5eca62dd242e5ce0a82adbdac13baa5a98b21eb33d9ef9e2b3d'),
 'AdvData/GRP/BST/ch_b.CRM': ('5fdf1fd0bef1b4ede6f4f0c585ce8d06a07a26c7ecd6e358af4404180fffe59b',
                              '223d762eb7ba7928e5a3b216dcfc1e06b3299944c2ab902ad4215b249b0406ed'),
 'AdvData/GRP/BST/hd_a.CRM': ('d69b00bf731042b1efcb7003e740a976d2fe586d1b15ceb567746270685049e2',
                              'dd8a771bd54023268d1bdcca0f2bc7a8f9cb87daa444be1de0e7e7503602c7b3'),
 'AdvData/GRP/BST/hd_b.CRM': ('a2d96d10c089dd3fa6587cf20c7038d650d3e238a0a4da9c18376d1696c55a4b',
                              '0a47ff0afeaba2350de4494c0cd76569617e9225f77cefee90ab1040684eb72f'),
 'AdvData/GRP/BST/hd_c.CRM': ('65c43dd0dc3e07a2cdce42cf4d7510efbd2aa99efa9837caf8efe21ebd244064',
                              '3bea19ff738abef2b7fb4af07212931d0e6d7ba3224e07e8b7bfb5d1448fe408'),
 'AdvData/GRP/BST/hd_d.CRM': ('d0e1e35578f108d547a4b0c9f2d5e36bfab5ebc02d7df5ffc4fb2a582eea84b3',
                              '8ae2e7cb2179ecd463165e17cee3110778825b50ab5018ffd0bb74a94556a6d0'),
 'AdvData/GRP/BST/hm_a.CRM': ('ea75c7658aafd17286a3c8458b2b5a9452a3a1be67cd1da7eff4bb58c5154af8',
                              '0791b69dc21c87c8549a3245d3893959b4dddd88ae52d39bd309e3e0d32ad0ca'),
 'AdvData/GRP/BST/hm_b.CRM': ('4b9f0f0253bbc2cd48cc9721bec0daba7368236e0ff908c7f6cc16591f44446b',
                              'fcb1a8b2de1993017284a4abec16d456fd36f2a2fa9e28682daa9f484cee29dc'),
 'AdvData/GRP/BST/hm_c.CRM': ('4f07acdc7904f59859cc86ac69b9acf1c09170164a86ee542c2c314acdc57380',
                              '7e1bada13bc2ef9dff9df67e223ad40f44f30345c6837b8eaa74f9f549b30d29'),
 'AdvData/GRP/BST/hm_d.CRM': ('917ef46dd05f063617810e88e47b28ee097ee8f572a091c493234913ef3a399d',
                              '5825ada15945163473147190b672900d2e9285c7bbca4823e960fd8870cc4e27'),
 'AdvData/GRP/BST/hm_z.CRM': ('e932de27925eb2788bea03bf7c8cc78ee7956108484f2f94c9b6a16070fce893',
                              '5b733a8c0f5994306d7268b8c501aa45653f1a0bbdd1bfae9c45b3cad1341878'),
 'AdvData/GRP/BST/io_a.CRM': ('6e5d8d03be759ebed17c50aeed5ad4354d2a3efabc26437d348a0aed246f6cd3',
                              '00e397fc1309ca2335c95a16c25a077a7f1322afe355c31b34c453495e8e0178'),
 'AdvData/GRP/BST/io_b.CRM': ('2f9274974cacc622358e962a707af2995b03dde642726a60deff4c9e7d61d5c5',
                              'e2ce7f486ead6ec29805cc07c68f082223f9150632ae3ea1282222136ab2a55d'),
 'AdvData/GRP/BST/io_c.CRM': ('96837ff73a5872e6aaf57343180522e7d8d7be171c0f1565165836305d460f74',
                              'ca30e02a6c9942189279bf23410b8779717ee4e644489a049f3c498fa9efbd2b'),
 'AdvData/GRP/BST/io_d.CRM': ('412a4d2bff6293d9fd8509706965bc1893ad6af2449a763811c3291e4ead7157',
                              '33cb594fb29f1861367e0a222b92ff2397a6542f507b93773bb1260b7182034d'),
 'AdvData/GRP/BST/me_b.CRM': ('216884edb35bc9fe378489af194d34aec0724208d188bbdec6154bfa153849e0',
                              '8d3b372d2e5b0a64460af90d91da6d80115ad179e89e151b5756290f6d4c3d46'),
 'AdvData/GRP/BST/ne_a.CRM': ('3241fc9ca898518d7a01d8f93a283b0b883692d8272be0dd7894d1cbcd401456',
                              '9b0e0c5fe9404accdaf998194e80f350005ea744a7fa8f443e7ff56d048ce801'),
 'AdvData/GRP/BST/ne_b.CRM': ('d5d3aa8b70525d9c2db448773f0cb5d1c1859a5aef9439abf76285d05a557e52',
                              'dc60bcc6b17bb794db0683f903888019a192faf40fd3b9c8878288cec1d9b6b5'),
 'AdvData/GRP/BST/ne_c.CRM': ('44f73c4ca8dd092bab9788c4edf60d9be921d5313d33e1794ba5895528e1d980',
                              '24373264d5512db137adaffe80c4f7899bcfc1bc471285ca2b6a832c1adc8724'),
 'AdvData/GRP/BST/ne_d.CRM': ('89f14a68f5ada1203db315727739af5bab134ed63de135b3c7434be0411a5fd8',
                              'b884b74f3c362eb79367c3a3ac6f8a8877aa3cabff68de7d48de3033323ff00c'),
 'AdvData/GRP/BST/pr_a.CRM': ('e84e0965eec7c2123d7add9eed6244050a93d926b293ec616802921e44064458',
                              'b14e755052d55a8e3391c31df33bc9e731ae7cb7f4dc2da803f624b0225d3c9a'),
 'AdvData/GRP/BST/ym_a.CRM': ('8f83598e6528cdc54b2c59524774cea66eeefae200e6ef186067e12563b98b6d',
                              '581277ba957c9075013f4e9c54676335173210f4d552a25f9eeb7a652348ab2c'),
 'AdvData/GRP/FACE/am_a.CRM': ('8ae4b7ba69c1cc4361bd14d45cc1b0f2c3568a403580a0df64e95760393959b3',
                               '2efe91d3047825bfd357d5b94945c008bf7da061ccde48627d79676e9d16a5a8'),
 'AdvData/GRP/FACE/am_b.CRM': ('0b40f1a977403b10e3a7bf26dc69021eab444603b4de16caddd074556ad62b20',
                               '7aaf892c178514a837e0062473c9e3208f875ebc9eb3a004fe27e6cb4aa1f7f1'),
 'AdvData/GRP/FACE/am_e.CRM': ('70ca7e0d12e1f0ac15a71549e2dc835ddb8e51798fc675491bac44a1388a62b4',
                               '533cdb6e893d1b0021f9cc14b5b8bc63ec9e9d4467ea0059220687632599e740'),
 'AdvData/GRP/FACE/ch_b.CRM': ('9dc985ec5fd6134b7129a3d3cc68f659e87cc3be1fa9fc5da9362eb94423717a',
                               '21355043a009c7e9ed52a037d777a3a5a209821ca06ecededc53ebfcec40c3da'),
 'AdvData/GRP/FACE/hd_a.CRM': ('2da6953d1af601e9df94d7e70c3d51014a5821fdf1143e9c6e0bb67a8fd98d8b',
                               'd57076495c61b6fceb53fbf82f00a9441618a812eaf7e91586177226dfdb8f2a'),
 'AdvData/GRP/FACE/hd_b.CRM': ('e607849136b01848e9f54629c9282c6ba1334e66855b8c8908c2684f29ba8b2f',
                               '3be7da3e1e2d4b96f39e91fccdd40e1a0f2ed5374cee4b0c3cc986182d803759'),
 'AdvData/GRP/FACE/hd_c.CRM': ('aa041dd8bac79eea021074fd9265f0c281075039754c80c85edc0d7d3acdfee1',
                               'ee68ba0f82a97c4dfeb0b9e645d16b426a8929698ddd419b9b67bb8161fdf037'),
 'AdvData/GRP/FACE/hd_d.CRM': ('59377f021ee46c4e02f3373859dd306f38f6f2eb287c75ffb308c7b7ba5ccc0b',
                               '85461728001dd066fb1880c16f1676ce58600261391cb9fe3bdd33b6fd42673e'),
 'AdvData/GRP/FACE/hm_a.CRM': ('b911e9dcb637b83b82d55fd83fc55b3f9d615223410909de1811a9f2985fdd2e',
                               '1deb61d5a8ce8fce30c031bb11dcb0ca6c73b5999caae75ada86dd13125fb035'),
 'AdvData/GRP/FACE/hm_b.CRM': ('a4cd40e6c9b84cb8f990446f8bf583a8960d3b96b38213b689d467d21a493bad',
                               '1d951de353f46f5086c011583bde0fc7d6a62fd55b056bf238b8fc55fb91806f'),
 'AdvData/GRP/FACE/hm_c.CRM': ('7532b0f74bfffd888bb703d15a606c17f19f582198eec6aa5c5bce64bb4321c7',
                               'a6b5e8ce5208e79ae3d5351254c98c56df419c9ca66dcb5cd5c22164b929ca2d'),
 'AdvData/GRP/FACE/hm_d.CRM': ('d10d7e401f588cdc5d97f1ded75562f6f7eafb9d41fd68b3decba4d3d9aa37e8',
                               '56699a628746fe646cbfa8f24c47e2b7df2ccd8542e5a61e555d671302699f21'),
 'AdvData/GRP/FACE/hm_z.CRM': ('71b54ba6909de1120664207eca25edc34d776a524c2ed571c28906130016eaa9',
                               'cd79bb1ef32f8f4a743b43c2da40716d5b131f6af8a18de27fe16307c2cb6f51'),
 'AdvData/GRP/FACE/io_a.CRM': ('c8757b916c59b05eb994757c8984d903a7059fbcb6edc5c160eada1ca291d079',
                               '39cf0c4d7a9b14b72f9897430561f224f6867bddcdd5e7e5140bad2817f3d579'),
 'AdvData/GRP/FACE/io_b.CRM': ('d2e142ed76c2e21dd0c534ac96f072e8a4bb63fe9998b3ef47232649b3b71227',
                               'b950adc900ee637b5885a2c9d75ee96940bc52760a23fc60bd9563a41c147e90'),
 'AdvData/GRP/FACE/io_c.CRM': ('fdaeb1f56a929d40e55dbf3698f28ad4c79c75347cf8b3fe89d8c644452e9f23',
                               '63553627f4aa2bca06dfcd73bde2430942340d32f07f43c9517f5f8e52696e1e'),
 'AdvData/GRP/FACE/io_d.CRM': ('5414e1b2b04dfb1e3b7743b4b3ea33ed10b3e6cdc00031479fdbfb9e1eab3d1b',
                               '82760675ada810e875d5c2a24e7344a74f7588fbac75038f96b73ff1a7bf47c0'),
 'AdvData/GRP/FACE/io_e.CRM': ('d02f498d13c5b4062f779ca838c6fb246e35171ee01652fb25300c7d8afb7d01',
                               '92a54827831d05e67e43aaa2ee121f1ad2b03d730435b543e0fcb487d3679a11'),
 'AdvData/GRP/FACE/me_b.CRM': ('be9e814a9475d1b034a2e1544ad214d377f87888deb934a88bc001b9c5e8d9b0',
                               'd5e4ea84121142a636aa81cdea3d7ace3ca1f5b1ca36d0b45fd76cd4374f0607'),
 'AdvData/GRP/FACE/ne_a.CRM': ('82364610c6244f60a6320400ba4c86a103e424ff5f92e3438367fb2da28111eb',
                               '131de9b31dec8e3ab20bbeb0201ed83875e012679c7c31223988b0581d1ac915'),
 'AdvData/GRP/FACE/ne_b.CRM': ('5b303eabdcd7d5bec169ec86df1b851b1d46a6ecddbe0d6ea29e8bfab282a233',
                               'bdc9515d72c2313db83efc78ce845463eff70d084ddc738abf66e34363aee183'),
 'AdvData/GRP/FACE/ne_c.CRM': ('63d02d5894da20eb2b6f2744e6d29a51ab82cc15300e4991cf84ce4f8afc73ad',
                               'afff4344a626827455912d13a8d0e34e5d0b5088120c3b225f206543a18a6596'),
 'AdvData/GRP/FACE/ne_d.CRM': ('d615f5fc1ad0c7992aa6ba3c78fba51b0e466d85b9aba1427049f0f6dc2bb41f',
                               '24bb77e9b1303f6bddb36e1442d9d71077ae83c8c87ae709e187be6581f44ce9'),
 'AdvData/GRP/FACE/pr_a.CRM': ('2071413863c00af4cc480bf3801b7c17a3325107edfa977cd05dbfedd50b1eba',
                               '23200279c8d518a13d265a0f80dd4b2514fc7da08a0ee673bf220630a1b5bed4'),
 'AdvData/GRP/FACE/ym_a.CRM': ('cc0f6ca89346767eed890970165ac2fc1bc5972ab17f29d30ef242236dce53e5',
                               'a062cfbc9d7651203cb6bd4885af1323725fb48a85896565fc912d50e7523000')}


def fingerprint(config):
    return sha256(json.dumps(config, ensure_ascii=True, sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest()


def applies(profile, name, path):
    if (profile.get('profile_id'), profile.get('version')) != PROFILE:
        return False
    if not (name.lower().endswith('.crm') or path.lower().endswith('.crm')):
        return False
    if name != path or name not in STOCK:
        raise PatchError('invalid_outputs')
    return True


def matches_size(original, revised):
    if min(original, revised) < BLOCK:
        return False
    longest = revised if revised < 2 * BLOCK else BLOCK + revised % BLOCK
    return longest <= original


def inspect(codec, source, config):
    native = codec.inspect(source, LEGACY).state
    bases = frozenset(slot.base for slot in native.slots if slot.base is not None)
    if bases != frozenset(config['bases']) or graph_pin(source, native, {}, bases) != config['graph']:
        raise PatchError('invalid_outputs')
    return native


def stock_spans(codec, original, patched, config):
    try:
        before = inspect(codec, original, config)
        after = inspect(codec, patched, config)
    except GameAssetError as error:
        raise PatchError('invalid_outputs') from error
    if before.physical != after.physical or len(before.directory) != len(after.directory):
        raise PatchError('invalid_outputs')

    spans = []

    def record(old_offset, new_offset, length):
        if spans:
            old, new, size = spans[-1]
            if (old_offset, new_offset) == (old + size, new + size):
                spans[-1] = (old, new, size + length)
                return
        spans.append((old_offset, new_offset, length))

    record(0, 0, 16)
    for n in range(len(before.slots)):
        start = 16 + 32 * n
        if before.directory[start:start + 4] == after.directory[start:start + 4]:
            record(start, start, 32)
        else:
            record(start + 4, start + 4, 28)
    edited = 0
    admitted = frozenset(config['bases'])
    for n in before.physical:
        codec.check()
        a, b = before.slots[n], after.slots[n]
        if (a.name, a.base, a.delta, a.marker) != (b.name, b.base, b.delta, b.marker):
            raise PatchError('invalid_outputs')
        old_data, new_data = read(original, a.offset, a.extent), read(patched, b.offset, b.extent)
        if new_data == old_data:
            record(a.offset, b.offset, a.extent)
        elif n in admitted:
            if old_data[:40] != new_data[:40]:
                raise PatchError('invalid_outputs')
            try:
                state, _ = setup_image(new_data, 0)
                decode_native(state, 0, codec.check)
            except GameAssetError as error:
                raise PatchError('invalid_outputs') from error
            edited += 1
            record(a.offset, b.offset, 40)
        else:
            if a.base is None or a.extent != b.extent or normalized(original, a) != normalized(patched, b):
                raise PatchError('invalid_outputs')
            record(a.offset, b.offset, 8)
            stop = 40 if a.delta is not None else a.extent
            record(a.offset + 12, b.offset + 12, stop - 12)
    if not edited:
        raise PatchError('invalid_outputs')
    return tuple(spans), edited


def write(original, revised, destination, *, profile, name, path, source, output, checkpoint=None):
    if not applies(profile, name, path) or not matches_size(source['size'], output['size']):
        raise PatchError('invalid_outputs')
    stock_pin, config_pin = STOCK[name]
    if source['sha256'] != stock_pin:
        raise PatchError('source_changed')
    definitions = [row for row in profile.get('sources', ()) if row.get('name') == name]
    if len(definitions) != 1:
        raise PatchError('invalid_outputs')
    row, = definitions
    archive = row.get('archive') or {}
    config = archive.get('config') or {}
    if (row.get('sha256') != stock_pin or archive.get('codec_id') != CODEC or archive.get('version') != '1.0.0'
            or config.get('variant') != VARIANT or fingerprint(config) != config_pin):
        raise PatchError('invalid_outputs')
    check = checkpoint or (lambda: None)
    baseline = sha256()
    original.seek(0)
    while chunk := original.read(1024**2):
        check()
        baseline.update(chunk)
    if baseline.hexdigest() != stock_pin:
        raise PatchError('source_changed')
    ranges, _ = stock_spans(SpriteArchive(check), original, revised, config)
    proof = delta_shifted_xor.encode(original, revised, destination, source['size'], output['size'], ranges, check)
    if (proof['original_sha256'], proof['output_sha256'], proof['literal_bytes']) != (stock_pin, output['sha256'], 0):
        raise PatchError('output_changed')
    return proof
