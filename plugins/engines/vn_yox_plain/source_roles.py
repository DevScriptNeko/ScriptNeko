# SPDX-License-Identifier: GPL-3.0-only
"""Credit a single primary speaker only when a source cue disambiguates it."""

from dataclasses import replace
from hashlib import sha256
import json

from scriptneko.sdk import Document

from .mob_roles import NarratedRoles
from .sce import TEXT, fail
from .voice_routines import code_pin


FORMAT = 'vn_yox_plain:musicus-sce-source-roles'
# Pins are generated for one exact Steam script edition. Text repointing
# doesn't change the instruction digest. Verify the original pool as well.
CAST = 'ea896813e61e42b8fe6114a3167057cd893a42396a38edd2b82c863fd508adc7'
# Code fingerprint -> (stock pool length, pool digest, overrides by TEXT address).
# Values are only role metadata, never game dialogue.
EDGES = {
    '06c0ae7c56c302d51c91965aac711d9e35ab26540677fe23086a22f6f66528b3': (100, '21669d372ea7c67191f1cd5e08206f321c37b68c12f4c1647ddf6265d25abfea', (
        (3873, 93, 'MOB/UNI', 'Mother (scene 168)'),
    )),
    '165ac6e3ee7197756cc60104384eeb69d39d087a37e79d5dbef08dbf8a85eb47': (376, '410843af261c390046a5617d2e238da68f7139c85e8250f2f8a1c168cffb45f7', (
        (12812, 288, 'MOB/UNI', "Ogawa-san's mother"),
    )),
    '390b70793109839fd2b4bd7a99049174e1f6e88206b4796107ea0d524da8e8b7': (291, '11f6a171571e00ff1f434778df29b9049fb585cfe6a21a96f7793f6c20fe9fd6', (
        (6622, 154, 'MOB/UNI', 'Teacher (scene 97)'),
        (9689, 220, 'MOB/UNI', 'Teacher (scene 97)'),
    )),
    '3dd27f739ee3b6ab90173db810aa3ae8354998461c2fb7801cfb5b16883b0dff': (302, 'c4a9570d8a45721ddeb72fc76200775bdbe1b37c92d3cae1b7b17ce6e5684709', (
        (3651, 82, 'MOB/UNI', 'Ryo'),
    )),
    '441a66c384dc8ae6edcbad898bbe8e22c8b8b08e0270ec8f52820c3115310620': (278, 'c17c3c62f5de785da6faa680d9035a66383fc058e07bcbd882aaf4dde730abdf', (
        (8030, 218, 'MOB/UNI', 'Mother (scene 61)'),
    )),
    '7470af649ca667d8576cbabf9deb9dfa64b154a42a6100dd334f0238daa9f0c7': (137, '49b71f30c064332034267b3daa21103b80055b54fb229c06c3332b79b7108797', (
        (563, 8, 'MOB/UNI', "Narrator's boss"),
    )),
    '758f07035df2358b67f6a8a3e3570615af2ffe9ad75a8c86063f55d2913284a6': (328, 'e35ff16553f190821b4f328e70e94bdb4b4480a112e11d556e670031c018476c', (
        (4986, 109, 'MOB/UNI', 'Nozaki-san'),
    )),
    '7635743e964a9fc711572e5690f6f0c7f609255813425532d63956cc64d16866': (293, '58e05c885270417685d6e429f110cda5d4ce0e80874b5d2bde946d3ccbf63851', (
        (10513, 223, 'MOB/UNI', 'Yoshikawa-san'),
        (6601, 140, 'MOB/UNI', 'Suzuka'),
    )),
    '77c4d639f817cec17c33611527d51156b8963ae1c1b92b5d4307f566e776e9f3': (119, '4d8a14245febd674620a34a8a2186ffc76d9ae9cf9338527b6ccdd299d9ffcf8', (
        (1003, 19, None, 'Kaneda'),
        (1009, 20, None, 'Kaneda'),
    )),
    '7a639bed0b2c8c9ab3014351f0c2d50d200b735344069064709ede21575c39ee': (471, '0ec054829b5fc0ed17ccbd542167db1eb3d8ed0643f552c1f0045b6c64582c67', (
        (4897, 120, 'MOB/UNI', 'Female singer'),
        (12030, 284, None, 'Kaneda'),
        (12036, 285, None, 'Kaneda'),
    )),
    '816682ba1440cc4a1eadc3286ea8fa41c7950e9ded48c9c44d71e65996900dda': (105, 'cbb9fdbd0c373fc62854fde4dee2cd6a7a98394da01323867185104ae7b1876f', (
        (715, 12, 'MOB/UNI', 'Mari-san'),
    )),
    '84f4beb2320a0bd3c78d8987efac3c71257403ea9bb2a0b02c14a7480793cfc6': (135, '5d31e9e14bedc6568c95186d9fab92b34afef1c785d3ff7cbddab6f03f61fab4', (
        (3721, 80, 'MOB/UNI', 'Social worker (scene 134)'),
        (5797, 130, 'MOB/UNI', 'Nurse (scene 134)'),
    )),
    '858b58d6ec609062ccbcbab7fba0d209ea5bdf1961f51c31ca5e617ce3e17adf': (173, '5316ec97b2e20caf735b578da0799c81463d63a516d0d2466bc4eae5942a2f4d', (
        (5657, 141, 'MOB/UNI', 'Nurse (scene 120)'),
    )),
    '95a7b82b418f88053b35ad0409857ae1e507351399d018ee0f71471e6909c32a': (234, 'c5c2e855ecab2f969027f16c9ce5809d4903da37c1d294d722764f5b2d66e150', (
        (3668, 104, 'MOB/UNI', 'Man at the back table'),
        (4102, 114, 'MOB/UNI', 'Ryo'),
    )),
    '96ef2760825eb8bb76c54237ad96d3796d843e7f3cc2bbf50ab9f141a1db0978': (365, 'bbf836f9c2d6606069856606d97a7991c2cabbda9aa2e5fe652794d75a77a32c', (
        (5859, 135, 'MOB/UNI', "Ozaki-san's mother"),
        (6703, 152, 'MOB/UNI', "Ozaki-san's mother"),
    )),
    'a6156bc18f7030643cfd8db80b26c7e5b46de0985405f910b7ceb64c5b90f1e0': (156, '722d19bd1de259dfcc1b27d71f11aaf8f21174c9214adad608923bc79235c5ec', (
        (520, 7, 'MOB/UNI', 'Kamoshida'),
    )),
    'afd83bee33f232fe7c77efbdee78538e7d040e5782fc28d3f4d84b889e6e1d08': (291, '368b89d709ba3c032eddb7682761e6ec37ea40f293d00c2daa121deed557c142', (
        (527, 9, 'MOB/UNI', 'Studio owner'),
    )),
    'b986c8450c3bd38f634f1e1cc1c0a646f7512ef30a1007e2a924109495a766f9': (115, 'e30a8ca2f11abb20fed4c595d18e9e906e42d0b1d92090a446558323adb3406e', (
        (758, 13, 'MOB/UNI', 'Ken-san'),
    )),
    'b9b57910fc7cf1da511b389ce4a0a823876f27fff86bfa7875d9b15bc27a5808': (235, 'f6676d595f75f5d594107e8ed0010e641ac7b7dcc6d5b23685407d7dc1b210fe', (
        (2407, 58, 'MOB/UNI', 'Staff member (scene 58)'),
    )),
    'bd033d1bf847cb69ea4140d6260c8e45d9e36d23b8a0f7014fb4b083f4fece55': (474, 'd45d09f4f8863f5782e46bc414f8b1aab1ada7dae37c0353412d5a798f8ff9f5', (
        (9866, 271, 'MOB/UNI', 'Staff member (scene 51)'),
    )),
    'c0bfeaea39d749909cd6b404f806b6b2f056c6aa42bfca0ffd4c87964d6596f9': (143, '12f31fb37836f8015bf04517e1ab4751defd12969d9a80a8681a8d47fbbdcce8', (
        (5319, 129, 'MOB/UNI', 'Psychiatrist (scene 165)'),
        (5459, 134, 'MOB/UNI', 'Doctor (scene 165)'),
    )),
    'cefc19888246a43f4ec94a625a0e0c3601244ee538df3a8267dae4db90b5b8bb': (101, '43adb2a7000eac515300757c5ea3bef06d39316b72c0079ce1f3f3dbaa005dc2', (
        (2391, 56, 'MOB/UNI', 'Magician'),
        (2616, 66, 'MOB/UNI', 'Music critic'),
    )),
    'd0864c5a314bbe6ac469fa57db242427efe39d2343781a76835f0f9cae699cc6': (162, 'e2d080ca42dbe04e257ac234450ee214a520cb1677a0254f8579c695a47613e4', (
        (4136, 111, 'MOB/UNI', "Fuga's father"),
    )),
    'd618380b5840d3170cbf8a79557184e6088e184bf6290a0776257041aa013e4d': (212, '21a5e3d6bc1f0ba38f56951171e6f4253b6c8a047370af3ecb68fa51e4be5bb4', (
        (5062, 124, 'MOB/UNI', 'Rok-kun'),
        (6625, 153, None, 'Mikazuki Hanai'),
    )),
    'eb2e9210cc4a1aa22e68cf3c82386287181fd24933c3c9ec7d67fd1733910c78': (137, '4ba24bdaaf526a9fae06274beb498c6dc2a360b57204fc69215b5bd777a5ed19', (
        (4491, 103, 'MOB/UNI', 'Social worker (scene 128)'),
    )),
    'ebb9cec4798aaa9ab415b4f612fe9f133bd29f3aeb97fd03cc9cb791f467a3a9': (535, 'd3e14a95770d2b2b151ba656cae66f1bc163929b627ca474d95cca452424d843', (
        (906, 20, 'MOB/UNI', 'Newscaster'),
    )),
}


def _check(config):
    NarratedRoles.validate_config(config)
    encoded = json.dumps([dict(config[k]) for k in ('character_aliases', 'display_names')], sort_keys=True)
    if sha256(encoded.encode()).hexdigest() != CAST:
        fail('config', 'Use the exact original MUSICUS! cast and alias table')


class SourceRoles:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'
    validate_config = staticmethod(_check)

    @staticmethod
    def _project(document):
        script = document.state[0]
        record = EDGES.get(code_pin(script))
        labels = {}
        if record:
            count, digest, links = record
            if len(script.offsets) < count:
                fail('snapshot', 'The original MUSICUS! string pool is incomplete')
            end = script.offsets[count] if count < len(script.offsets) else len(script.pool)
            if sha256(script.pool[:end]).hexdigest() != digest:
                fail('snapshot', 'The original MUSICUS! speaker evidence changed')
            active = {pos: args[0][1] for pos, op, args in script.rows if op == TEXT}
            speakers = {u.key: u.speaker for u in document.units}
            for pos, original, old, role in links:
                key = f'sce-{pos:06x}'
                if (pos not in active or (active[pos] < count and active[pos] != original)
                        or key not in speakers or speakers[key] != old or key in labels):
                    fail('snapshot', 'MUSICUS! source attribution is inconsistent')
                labels[key] = role
        # The two symbols share a native slot. Keep it as provenance in the
        # snapshot, never present it to the character database as one person.
        shared = tuple(u.key for u in document.units if u.speaker == 'MOB/UNI')
        units = tuple(replace(u, speaker=labels.get(u.key, None if u.speaker == 'MOB/UNI' else u.speaker))
                      for u in document.units)
        return replace(document, format_id=FORMAT, units=units,
                       state=(*document.state, ('MOB/UNI', shared)))

    def parse(self, raw, config):
        _check(config)
        return self._project(NarratedRoles().parse(raw, config))

    def render(self, document, replacements, config):
        _check(config)
        if type(document) is not Document:
            fail('contract', 'The MUSICUS! source roles require a native document')
        base = NarratedRoles()
        original = base.parse(document.raw, config)
        expected = self._project(original)
        if expected != document or expected.state != document.state:
            fail('snapshot', 'The MUSICUS! source attribution changed')
        return base.render(original, replacements, config)
