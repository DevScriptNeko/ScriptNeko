# SPDX-License-Identifier: GPL-3.0-only
"""Installed Spanish CSV story projection with native narrator names."""
from .love_money_es_ui import LoveMoneySpanishUIArchive, VARIANT as UI_VARIANT
from .love_money_named import LoveMoneyNamedPackage, LoveMoneyNamedText
from .love_money_package import LoveMoneyPackage
from scriptneko.sdk import GameAssetError, NativePackageContext


FORMAT = 'vn_unity_container:love-money-es-native-narrators'
PACKAGE = 'vn_unity_container:love-money-es-named-story-ui'
VARIANT = 'love-money-unity6-es-native-narrators-v1'


class SpanishStoryPair(LoveMoneyPackage):
    locale_path = 'Assets/text/translations/game/scenario/es/'

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale != 'es':
            raise GameAssetError('context', 'Select the installed Spanish source slot')


class LoveMoneySpanishText(LoveMoneyNamedText):
    format_id = FORMAT
    variant = VARIANT
    locale = 'es'


class LoveMoneySpanishPackage(LoveMoneyNamedPackage):
    codec_id = PACKAGE
    variant = VARIANT
    locale = 'es'
    ui_config = {'variant': UI_VARIANT}

    def __init__(self, cancellation=None):
        self.story = SpanishStoryPair(cancellation)
        self.ui = LoveMoneySpanishUIArchive(cancellation)
