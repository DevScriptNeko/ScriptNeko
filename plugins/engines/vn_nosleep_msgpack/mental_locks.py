# SPDX-License-Identifier: GPL-3.0-only
"""Optional UI labels paired by Lock.Define with the source hint in Enter."""
from scriptneko.sdk import FormatError
from .english_ui_text import EnglishUiMap, EnglishUiLinkedText, EnglishUiPackage
from .nosleep_controlled import NativeMap

LOCK_KEYS = {
    '5f9e5c0378a6641b9917cc31eea50f7b09e2f719c82849da7c75944b34b16538': ('lock_001', 'lock_002', 'lock_003', 'lock_004', 'lock_005'),
    '7e0c2e78d374b8a97f0f58c77f95c190e325c932f248e9bae136319acb77e4b7': ('lock_001', 'lock_002', 'lock_003', 'lock_004', 'lock_005'),
    '8b335ac4aceb40a5ba384460b0f85cdd4a8c4d331018832d4127009909d85c07': ('lock_001', 'lock_002', 'lock_003', 'lock_004'),
}
CONFIG = {'variant': 'nosleep-v47-english-mental-locks-v1'}


class MentalLockMap(EnglishUiMap):
    def __init__(self):
        super().__init__()
        for layout, names in LOCK_KEYS.items():
            prior = self.allowed.get(layout, ())
            for name in names:
                if name in prior or 'somnium_guide_' + name[5:] not in prior:
                    raise FormatError('variant', 'Expected the original guide and lock layout')
            self.allowed[layout] = prior + names


class MentalLockText(EnglishUiLinkedText):
    format_id = 'vn_nosleep_msgpack:english-lock-text'

    def __init__(self):
        self.base = NativeMap()
        self.base.map = MentalLockMap()

    @staticmethod
    def validate_config(config):
        if dict(config) != CONFIG:
            raise FormatError('config', 'Select the English mental lock recipe')


class MentalLockPackage(EnglishUiPackage):
    codec_id = 'vn_nosleep_msgpack:english-lock-package'
    text_config = CONFIG

    def __init__(self, check=lambda: None):
        super().__init__(check)
        self.format = MentalLockText()
