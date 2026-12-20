# SPDX-License-Identifier: GPL-3.0-only
"""Source-paired native labels. Only known table layouts and positions are enabled."""
import json
from hashlib import sha256
from scriptneko.sdk import FormatError, GameAssetError
from . import binary, mental_locks as locks
from .nosleep_controlled import NativeMap


TABLES = {
    'ChapterId': ('a75758e1c4c3ef75c54dfec977ec987df41c04d9503454815a9501c2f37105b1', ()),
    'CharacterId': ('d66988850a51156994e434e9a810c9881ee35d1de1371e0aeab1a399e78d128c', (0, 22, 31, 32, 35, 37, 48, 52, 53, 68, 69, 84, 85, 86, 87, 88, 89, 93, 94, 95, 104, 105, 114)),
    'DateId': ('029133fbc9f18f06c799db230f827f65c6d5575fdcd34c6cb871073b784afe51', (76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125, 126, 127)),
    'LocationId': ('eae2384f794baf02514a72edf227adf2cce04259ef1ae95661efd0ce719502e4', ()),
    'PsyncA_Announcement': ('59fb899b0d7d8ac43dda513aa9f03aada0e6977658b9ab65ffd0ffcac5f32525', ()),
    'PsyncA_ItemDetailId': ('830e11f0bb9fb7889da9dd116e1aba723f686cac7ad8bd92299be88b07258dd2', ()),
    'PsyncA_ItemId': ('25515d209f7865f706591a1f8da3042df66f6c045ae3236e0f95c0c040cab30d', ()),
    'PsyncA_NodeTable_1': ('07aebcf438f0778a0f5ace7e0e92eb5caaa5332ff43ee052a02529f22043d276', ()),
    'PsyncA_NodeTable_2': ('7194d90f3353ac2eb5b78e21f2fee586396e86d8a5383a6a526b873a6b48b2ec', ()),
    'PsyncA_NodeTable_E4': ('e9fab30d5325b07aa8e7e162367246a23c920f564f1515e8c0d4215b6b522ddb', ()),
    'PsyncA_NodeTable_S1': ('55189dbcf32a7fd1bd6fddcf4a5eb8b0c09ed240cdeb6e419112cea00e03af73', ()),
    'PsyncA_NodeTable_S2': ('31f72be06587ca7d054afbbe863adaf01c900390223f452c30b3323c8104b5a3', ()),
    'PsyncA_NodeTable_S3': ('cfa6081e2f179ff4949ae374c8c4d023d5026eb81a711afadac0124b1905edae', ()),
    'PsyncA_NodeTable_inv': ('98f0d8628b2f0c14d933fcec84a6b018b31eab624f206c8fd18abd29497ccde4', (124, 144, 159, 254, 309, 383, 445, 527, 550, 845)),
    'PsyncA_QTEId': ('68bd629b7a9a88cf21272cd25c602eabaff0f26c773c450482ab0c5e11ff4c64', ()),
    'PsyncA_TutorialId': ('d501bf688f911c4f03bd0a895d981c4624b4afeb1c144bf5b670e6895f7fb70a', (122,)),
    'PsyncA_mapID': ('652340444f71c1329bdc630d57312f815ebea1dd4b78be55ccbba836ce6c73df', ()),
    'StaffrollText': ('a1c97d4f3e2236f7807187fda852f7ca8d8a01d2a86641dfb5478f47174b4999', ()),
    'SwitchVoice': ('89800a878a34130884766475aeb20b393cfce5e44efd404732d6440aadf08e5f', ()),
    'SystemMessage': ('362cab8bbeba7cfe7b0701356fb0bb016ef4f42eaa55e6e9f3191f111ad549f5', (41, 42, 43, 44, 45, 46, 47, 48, 60, 78, 79, 82, 83, 87, 159, 160, 161, 162, 163, 164, 165, 297, 298, 299, 300, 301, 302, 303, 337, 338, 339, 340, 341, 342)),
    'TitleId': ('e090ce3ae82002bec893ddcf7b42359a92c6cc759a55a24993cc3827cba4e6b2', ()),
    'Trivia': ('99bc3f8a6921ef3a5dade8a57219441c94070b39f5e530d58f72ee4349a34b66', ()),
    'bonusmenu_album_ID': ('fa95fadc5b38a2abfd50a15be657fa55bbc1591e673d9d8c892bdfbce43370e3', ()),
    'bonusmenu_another_end_ID': ('8d37a48905d3ddebdd5848dd7068445f345704ad7857033eca041b11143ae0cb', ()),
    'bonusmenu_dance_ID': ('b0b62685df583b8e558445102cce72eabe24da96042f6c8cff38f12713499646', ()),
    'bonusmenu_nobel_ID': ('f43717531d8b3489e1d79ec7f98a415a49b8f7af3372b9fd504ae0eb2f20095c', ()),
    'bonusmenu_top_ID': ('6f4e3030b894114aef987e8448e02bcaf85d98adead4a6ed46cdbcb78c12fe45', (4, 5)),
    'evaluation_ID': ('62637d6111bd5499ab0e6f1499c12db1f4a58d435c1e276bad2584ce9466dc85', (78, 79, 80)),
    'file_common_ID': ('f0c734848cdd72e9c607c7def81056a5153b41fdfb08dc4cd6907481ddc711ba', (5, 6, 7)),
    'file_guide_ID': ('7cfd250429caa23ffda730cf5d51402feaa58f37f6e51d203c1e3d3a91d0d78c', ()),
    'file_info_ID': ('8d72dc92a498d1b851b78b85fc133f35e98768197c21aa5d9792738a08eef7c9', ()),
    'file_profile_ID': ('14d3656b398ec6103d362fbe9654d036f37ed7e7b31abc85465ecd22a4119ecf', (1, 23, 33, 43, 53, 63, 86, 96, 106, 116, 126, 136, 156, 166, 176, 186, 196, 206, 216, 226)),
    'file_trivia_ID': ('ba2b0ef0786c7c4374e0aae65eb3310307e4c7cec3db63b8691d6398c2172bb1', ()),
    'flowchart_ID': ('6dfa23f85887b488227e9d7e1c81942a49489d87e3b45eba16421263e13f64ae', (73, 74, 127, 130, 188)),
    'optionmenu_options_ID': ('e1935d4f35085cbfa22462d572c46ef962f10106d8308deb017556666204c8b5', ()),
    'optionmenu_top_ID': ('51bc7d250402ed2bac317581c792952717aabe9f0eb2f336b4b274ebf3fa3500', (10,)),
    'saveload_ID': ('640b1f0a570ca574f0e340b1e56793b0624f5ae5d513a89797fdaac800a74fea', ()),
}
LAYOUTS = {layout: name for name, (layout, _) in TABLES.items()}


def sha(data):
    return sha256(data).hexdigest()


CONFIG = {"variant": "nosleep-v47-english-additional-labels-v1"}


def layout(raw):
    keys = [k for k, *_ in binary.read_map(binary.unpack(raw))]
    return sha(json.dumps(keys, separators=(",", ":"), ensure_ascii=False).encode())


class AdditionalMap(locks.MentalLockMap):
    def parse(self, raw, config):
        try:
            sig = layout(raw)
        except (binary.Refused, UnicodeError) as err:
            raise FormatError('format', 'Unsupported native label map') from err
        if sig not in LAYOUTS:
            return super().parse(raw, config)
        if sig in self.allowed:
            raise FormatError('variant', 'Expected a separate auxiliary label table')
        hidden = set(TABLES[LAYOUTS[sig]][1])
        keys = [k for k, *_ in binary.read_map(binary.unpack(raw))]
        delegate = locks.MentalLockMap()
        delegate.allowed[sig] = tuple(k for i, k in enumerate(keys) if i not in hidden)
        return delegate.parse(raw, config)


class AdditionalText(locks.MentalLockText):
    format_id = "vn_nosleep_msgpack:english-extra-message-text"

    def __init__(self):
        self.base = NativeMap()
        self.base.map = AdditionalMap()

    @staticmethod
    def validate_config(config):
        if dict(config) != CONFIG:
            raise FormatError("config", "Expected the additional English map profile")


class AdditionalPackage(locks.MentalLockPackage):
    codec_id = "vn_nosleep_msgpack:english-extra-message-package"
    text_config = CONFIG

    def __init__(self, check=lambda: None):
        super().__init__(check)
        self.format = AdditionalText()

    def snapshot(self, sources, config, context):
        baseline, data, projection = super().snapshot(sources, config, context)
        layouts = LAYOUTS
        for member in baseline.members:
            sig = layout(data[member.state.source])
            if (sig in layouts or member.name in TABLES) and layouts.get(
                sig
            ) != member.name:
                raise GameAssetError("layout", "Unexpected additional text table path")
        return baseline, data, projection
