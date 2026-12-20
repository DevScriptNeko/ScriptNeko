# SPDX-License-Identifier: GPL-3.0-only
"""Exact ZH-Hans named source and locale-specific UI transport."""
from functools import partial
from io import BytesIO

from scriptneko.sdk import FormatError, GameAssetError, NativePackageContext

from .archive import _aliases, _size
from .freeze import mapping
from .love_money_ch_text import canonical
from .love_money_es_ui import LoveMoneySpanishUI, LoveMoneySpanishUIArchive, canonical as canonical_ui
from .love_money_named import LoveMoneyNamedPackage
from .love_money_package import LOCALIZATION, SCENARIO, LoveMoneyPackage
from .love_money_text import OBJECT_LIMIT, MAGIC, unpack


FORMAT = 'vn_unity_container:love-money-ui-ch'
ARCHIVE = 'vn_unity_container:love-money-ui-ch-archive'
UI_VARIANT = 'love-money-ui-translation-xml-ch-v1'
PACKAGE = 'vn_unity_container:love-money-ch-named-story-ui'
VARIANT = 'love-money-unity6-ch-native-narrators-v1'


class LoveMoneyChineseUI(LoveMoneySpanishUI):
    format_id = FORMAT
    variant = UI_VARIANT
    locale = 'ch'


class LoveMoneyChineseUIArchive(LoveMoneySpanishUIArchive):
    codec_id = ARCHIVE
    format_id = FORMAT
    variant = UI_VARIANT
    locale = 'ch'
    document_count = 22
    replacement_guard = staticmethod(partial(canonical_ui, locale='ch', identity=FORMAT))


class ChineseStoryPair(LoveMoneyPackage):
    validate_story = staticmethod(canonical)
    locale_path = 'Assets/text/translations/game/scenario/ch/'
    opaque_unpaired = frozenset(('el/day29.csv',))

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale != 'zh-Hans':
            raise GameAssetError('context', 'Select the installed Simplified Chinese slot')

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        self.validate_context(config, context=context)
        streams, sinks = self.streams(sources), self.streams(outputs)
        if any(_size(sink) or any(_aliases(sink, source) for source in streams.values()) for sink in sinks.values()):
            raise GameAssetError('stream', 'Chinese rebuild requires independent empty outputs')
        current, opened = self.checked(streams, index)
        native = {}
        for key, stream in mapping(replacements, len(current.members)).items():
            pair = current.member(key).state
            if any(_aliases(stream, other) for other in (*streams.values(), *sinks.values())):
                raise GameAssetError('stream', 'Chinese replacement aliases an archive stream')
            size = _size(stream)
            if not 16 <= size <= 2 * OBJECT_LIMIT + len(MAGIC) + 4:
                raise GameAssetError('limit', 'Chinese native replacement exceeds byte budget')
            try:
                localized, scenario = unpack(self.archive.bundle._read(stream, 0, size))
                expected = self.text(opened[1], pair.scenario_key)
                if scenario != expected:
                    raise GameAssetError('metadata', 'Chinese translation edit changed native source scenario')
                self.validate_story(self.text(opened[0], pair.localized_key), localized, scenario)
            except FormatError as exc:
                raise GameAssetError('metadata', 'Invalid Chinese native story replacement') from exc
            native[pair.localized_key] = BytesIO(localized)
        self.archive.rebuild(streams[LOCALIZATION], opened[0][0], native, sinks[LOCALIZATION], self.config)
        self.archive.rebuild(streams[SCENARIO], opened[1][0], {}, sinks[SCENARIO], self.config)
        self.checked(streams, index)


class LoveMoneyChinesePackage(LoveMoneyNamedPackage):
    codec_id = PACKAGE
    variant = VARIANT
    locale = 'ch'
    ui_config = {'variant': UI_VARIANT}

    def __init__(self, cancellation=None):
        self.story = ChineseStoryPair(cancellation)
        self.ui = LoveMoneyChineseUIArchive(cancellation)
