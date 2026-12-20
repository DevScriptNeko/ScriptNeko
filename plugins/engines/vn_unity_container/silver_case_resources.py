# SPDX-License-Identifier: GPL-3.0-only
"""Additive exact The Silver Case package with separately defined native text families."""
from collections.abc import Mapping

from .silver_case_chapter import SilverCaseChapterText
from .grasshopper_native import GrasshopperPackage, fail
from scriptneko.sdk import FormatError, GameAssetError, NativeFile
from .silver_case_contact import CONFIG as CONTACT_CONFIG, SilverCaseContactLabels
from .silver_case_quiz import CONFIG as QUIZ_CONFIG, NAME as QUIZ_NAME, GrasshopperQuizTable

ID = 'vn_unity_container:silver-case-resource-textures'
EXTRA_VARIANT = 'silver-case-unity54-extended-resource-preserve-v1'
FILE = 'TheSilverCase_Data/resources.assets'
CHAPTERS = (1014, 1080, 1086, 1098, 1100, 1114, 1124, 1129, 1142, 1156, 1258, 1318, 1331, 1349)
CONTACTS = (1016, 1021, 1042, 1051, 1054, 1056, 1057, 1065, 1067, 1074, 1081, 1082, 1087, 1088,
    1108, 1118, 1119, 1121, 1126, 1134, 1136, 1145, 1154, 1170, 1171, 1175, 1204, 1215, 1218,
    1220, 1225, 1226, 1227, 1235, 1236, 1240, 1241, 1247, 1253, 1264, 1274, 1282, 1285, 1290,
    1296, 1308, 1313, 1325, 1330, 1337, 1361, 1369, 1372, 1380, 1381, 1390)
QUIZ_ID = 1222
MESSAGE_CONFIG = {'variant':'grasshopper-unity5-authored-message-dictionaries-v1','table':'dic'}


def member_text_id(path_id):
    return f'class-49/path-p{path_id}.textasset'


TEXT_MEMBERS = frozenset(map(member_text_id, (*CHAPTERS, QUIZ_ID, *CONTACTS)))


class SilverCaseResourcePackage(GrasshopperPackage):
    codec_id = ID

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping)
                or set(config) != {'variant', 'unity_version', 'asset_file', 'resource_files', 'text_members'}
                or config['variant'] != EXTRA_VARIANT or config['unity_version'] != '5.4.1p4'
                or config['asset_file'] != FILE or type(config['resource_files']) not in (list, tuple)
                or tuple(config['resource_files']) != (FILE + '.resS',)):
            fail('config', 'Select the restricted Silver Case extended resources package')
        selected = config['text_members']
        if (type(selected) not in (list, tuple) or len(selected) != len(TEXT_MEMBERS)
                or any(type(name) is not str for name in selected) or frozenset(selected) != TEXT_MEMBERS):
            fail('config', 'The Silver Case extended package has a pinned exact TextAsset list')
        NativeFile(FILE)

    def validate_text_replacement(self, entry, original, raw):
        super().validate_text_replacement(entry, original, raw)
        if raw == original:
            return
        # The source name is pinned by the superclass. The distinct native
        # structure and field spans are independently checked in each format.
        try:
            if entry.prefix == QUIZ_NAME:
                adapter, config = GrasshopperQuizTable(), QUIZ_CONFIG
            elif self.decode_selected_text(original).text.lstrip().startswith('{"CurrentViewNo"'):
                adapter, config = SilverCaseContactLabels(), CONTACT_CONFIG
            else:
                adapter, config = SilverCaseChapterText(), MESSAGE_CONFIG
            baseline = adapter.parse(entry.envelope + original, config)
            target = adapter.parse(entry.envelope + raw, config)
            if tuple(u.key for u in baseline.units) != tuple(u.key for u in target.units):
                fail('identity', 'Replacement changed The Silver Case native text IDs')
            changes = {a.key: b.source for a,b in zip(baseline.units,target.units) if a.source != b.source}
            canonical = adapter.render(baseline, changes, config)
            if canonical != entry.envelope + raw:
                fail('identity', 'Replacement changed data outside documented Silver Case literals')
        except FormatError as error:
            raise GameAssetError('variant', 'Replacement differs from its original Silver Case text family') from error

