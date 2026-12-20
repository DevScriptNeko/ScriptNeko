# SPDX-License-Identifier: GPL-3.0-only
"""Two separate stock room bindings for one reused native Yarn ID."""

from scriptneko.sdk import GameAssetError

from .norco_locale_fields import NorcoLocaleFields, NorcoLocalePackage
from .norco_locale_slots import LOCALE_SLOTS


IDENT = 'line:021413d'


class NorcoRoom80Fields(NorcoLocaleFields):
    format_id = 'vn_unity_container:norco-yarn-room-80-fields'
    role_slots = {**LOCALE_SLOTS, IDENT: ('object-000033', 'object-000036',
                  '5376743a7b4b4ab6763300d9dbe8fe4d2fb69c4ab09f860e4dfd4fe27bdd2045')}


class NorcoRoom114Fields(NorcoLocaleFields):
    format_id = 'vn_unity_container:norco-yarn-room-114-fields'
    role_slots = {**LOCALE_SLOTS, IDENT: ('object-000024', 'object-000027',
                  'bd2767aa73e6c7bb19b7273236444311d59af58bad0434b7e97de8b2018c320f')}


class NorcoRoomPackage(NorcoLocalePackage):
    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        self.format = self.field_type()

    def validate_config(self, config):
        super().validate_config(config)
        if config['asset_file'] != self.asset_file or tuple(config['text_members']) != self.members:
            raise GameAssetError('config', 'Select the exact stock room and its separate localized/fallback tables')


class NorcoRoom80Package(NorcoRoomPackage):
    codec_id = 'vn_unity_container:norco-native-room-80-fields'
    asset_file = 'norco_Data/sharedassets80.assets'
    members = ('class-49/path-p34.textasset', 'class-49/path-p37.textasset')
    field_type = NorcoRoom80Fields


class NorcoRoom114Package(NorcoRoomPackage):
    codec_id = 'vn_unity_container:norco-native-room-114-fields'
    asset_file = 'norco_Data/sharedassets114.assets'
    members = ('class-49/path-p25.textasset', 'class-49/path-p28.textasset')
    field_type = NorcoRoom114Fields
