# SPDX-License-Identifier: GPL-3.0-only
"""Dispatch qualified Love, Money source languages without duplicating wizard matches."""
from contextlib import contextmanager
from dataclasses import replace
from io import BytesIO

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError

from .archive import _aliases, _size
from .freeze import mapping
from .love_money_es_story import LoveMoneySpanishPackage, LoveMoneySpanishText, VARIANT as ES_STORY
from .love_money_ch import LoveMoneyChinesePackage, LoveMoneyChineseUI, VARIANT as CH_STORY, UI_VARIANT as CH_UI
from .love_money_ch_text import LoveMoneyChineseText, RecoveredChineseText, canonical_recovered
from .love_money_ch import ChineseStoryPair, LoveMoneyChineseUIArchive
from .love_money_es_ui import LoveMoneySpanishUI, VARIANT as ES_UI
from .love_money_named import LoveMoneyNamedPackage, LoveMoneyNamedText, VARIANT as EN_STORY
from .love_money_ui_text import LoveMoneyUI, VARIANT as EN_UI
from .snapshot import same
from .love_money_ru_named import LoveMoneyRussianNamedPackage, LoveMoneyRussianNamedText, VARIANT as RU_STORY
from .love_money_ru_ui import LoveMoneyRussianUI, VARIANT as RU_UI


PACKAGE = 'vn_unity_container:love-money-contextual-story-ui'
EXT_PACKAGE = 'vn_unity_container:love-money-contextual-three-locale'
FORMAT = 'vn_unity_container:love-money-contextual-story-or-ui'
EXT_FORMAT = 'vn_unity_container:love-money-contextual-three-locale-text'
VARIANT = 'love-money-unity6-story-ui-en-es-v1'
EXT_VARIANT = 'love-money-unity6-story-ui-en-es-ru-v1'
FOUR_VARIANT = 'love-money-unity6-story-ui-four-locale-v1'
PREFIX = b'SN-LMRR-locale-v1\0'
CHOICES = {
    'en': (b'E', LoveMoneyNamedPackage, EN_STORY, LoveMoneyNamedText, EN_STORY, LoveMoneyUI, EN_UI),
    'es': (b'S', LoveMoneySpanishPackage, ES_STORY, LoveMoneySpanishText, ES_STORY, LoveMoneySpanishUI, ES_UI),
    'ru': (b'R', LoveMoneyRussianNamedPackage, RU_STORY, LoveMoneyRussianNamedText, RU_STORY, LoveMoneyRussianUI, RU_UI),
    'zh-Hans': (b'C', LoveMoneyChinesePackage, CH_STORY, LoveMoneyChineseText, CH_STORY, LoveMoneyChineseUI, CH_UI),
}


def select(config, variant=VARIANT):
    if dict(config) != {'variant': variant}:
        raise FormatError('config', 'Select the exact installed EN/ES language router')


def metadata(raw, locales):
    width = len(PREFIX)
    if type(raw) is not bytes or len(raw) <= width + 2 or not raw.startswith(PREFIX):
        raise FormatError('variant', 'Missing native language projection header')
    lang, kind = raw[width:width + 1], raw[width + 1:width + 2]
    choice = next((row for key, row in CHOICES.items() if key in locales and row[0] == lang), None)
    if choice is None or kind not in (b'T', b'U'):
        raise FormatError('variant', 'Unknown native locale or file type')
    cls, variant = choice[3:5] if kind == b'T' else choice[5:]
    return raw[:width + 2], raw[width + 2:], cls(), {'variant': variant}


class LoveMoneyLocalizedText:
    api_version = 1
    format_id = FORMAT
    variant = VARIANT
    locales = frozenset(("en", "es"))
    version = '1.0.0'

    def validate_config(self, config):
        select(config, self.variant)

    def resolve(self, raw):
        return metadata(raw, self.locales)

    def parse(self, raw, config):
        select(config, self.variant)
        _, native, adapter, cfg = self.resolve(raw)
        return replace(adapter.parse(native, cfg), raw=raw, format_id=self.format_id)

    def render(self, document, translations, config):
        select(config, self.variant)
        original = self.parse(document.raw, config)
        if not same(document, original):
            raise FormatError('snapshot', 'Native locale document changed')
        header, native, adapter, cfg = self.resolve(document.raw)
        return header + adapter.render(adapter.parse(native, cfg), translations, cfg)


class LoveMoneyLocalizedPackage:
    api_version = 2
    batch_read_api_version = 1
    codec_id = PACKAGE
    variant = VARIANT
    locales = frozenset(("en", "es"))
    version = '1.0.0'
    can_write = True

    def __init__(self, cancellation=None):
        self.choices = {key: row[1](cancellation) for key, row in CHOICES.items() if key in self.locales}

    def adapter(self, config, context):
        try:
            select(config, self.variant)
            lang, _, variant, *_ = CHOICES[context.source_locale]
            return lang, self.choices[context.source_locale], {'variant': variant}
        except (FormatError, KeyError, AttributeError) as exc:
            raise GameAssetError('context', 'Select a qualified English or Spanish source locale') from exc

    def validate_context(self, config, *, context):
        _, native, cfg = self.adapter(config, context)
        native.validate_context(cfg, context=context)

    def inspect(self, sources, config, *, context):
        lang, native, cfg = self.adapter(config, context)
        index = native.inspect(sources, cfg, context=context)
        members = tuple(ArchiveMember(row.key, row.name, row.size + len(PREFIX) + 2) for row in index.members)
        return ArchiveIndex(self.codec_id, members, (lang, index))

    def checked(self, sources, index, config, context):
        opened = self.inspect(sources, config, context=context)
        if not same(opened, index):
            raise GameAssetError('snapshot', 'Native locale package or source language changed')
        return opened.state

    @staticmethod
    def prefix(lang, key):
        if key.startswith('story-'):
            return PREFIX + lang + b'T'
        if key.startswith('ui-'):
            return PREFIX + lang + b'U'
        raise GameAssetError('key', 'Unknown native locale member type')

    def read_members(self, sources, index, keys, open_output, config, *, context):
        lang, state = self.checked(sources, index, config, context)
        _, native, cfg = self.adapter(config, context)

        @contextmanager
        def wrapped(key):
            with open_output(key) as output:
                marker = self.prefix(lang, key)
                if output.write(marker) != len(marker):
                    raise GameAssetError('stream', 'Native locale output stopped early')
                yield output

        native.read_members(sources, state, keys, wrapped, cfg, context=context)

    def read_member(self, sources, index, key, output, config, *, context):
        @contextmanager
        def wrapped(_key):
            yield output

        self.read_members(sources, index, (key,), wrapped, config, context=context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        lang, state = self.checked(sources, index, config, context)
        _, native, cfg = self.adapter(config, context)
        real = {}
        for key, stream in mapping(replacements, len(state.members)).items():
            state.member(key)
            if any(_aliases(stream, other) for other in (*sources.values(), *outputs.values())):
                raise GameAssetError('stream', 'Native locale replacement aliases another stream')
            length = _size(stream)
            marker = self.prefix(lang, key)
            if not len(marker) < length <= 4 * 1024 ** 2:
                raise GameAssetError('limit', 'Native locale replacement exceeds its bound')
            stream.seek(0)
            if stream.read(len(marker)) != marker:
                raise GameAssetError('metadata', 'Native locale replacement changed selected source language')
            payload = bytearray()
            while len(payload) < length - len(marker):
                chunk = stream.read(min(65536, length - len(marker) - len(payload)))
                if type(chunk) is not bytes or not chunk:
                    raise GameAssetError('stream', 'Native locale replacement stopped early')
                payload.extend(chunk)
            real[key] = BytesIO(payload)
        native.rebuild(sources, state, real, outputs, cfg, context=context)


class LoveMoneyThreeLocaleText(LoveMoneyLocalizedText):
    format_id = EXT_FORMAT
    variant = EXT_VARIANT
    locales = frozenset(("en", "es", "ru"))


class LoveMoneyThreeLocalePackage(LoveMoneyLocalizedPackage):
    codec_id = EXT_PACKAGE
    variant = EXT_VARIANT
    locales = frozenset(("en", "es", "ru"))


class LoveMoneyFourLocaleText(LoveMoneyLocalizedText):
    format_id = 'vn_unity_container:love-money-contextual-four-locale-text'
    variant = FOUR_VARIANT
    locales = frozenset(CHOICES)


class LoveMoneyFourLocalePackage(LoveMoneyLocalizedPackage):
    codec_id = 'vn_unity_container:love-money-contextual-four-locale'
    variant = FOUR_VARIANT
    locales = frozenset(CHOICES)


class RecoveredChineseStory(ChineseStoryPair):
    validate_story = staticmethod(canonical_recovered)


class RecoveredStoryUI(LoveMoneyChinesePackage):
    def __init__(self, cancellation=None):
        self.story = RecoveredChineseStory(cancellation)
        self.ui = LoveMoneyChineseUIArchive(cancellation)


class RecoveredLocaleText(LoveMoneyLocalizedText):
    format_id = 'vn_unity_container:love-money-zh-recovered-text'
    variant = 'love-money-zh-two-stock-rows-v1'
    locales = frozenset(('zh-Hans',))

    def resolve(self, raw):
        if type(raw) is not bytes or not raw.startswith(PREFIX + b'Z'):
            raise FormatError('variant', 'Expected the recovered Chinese projection')
        width = len(PREFIX)
        original = PREFIX + b'C' + raw[width + 1:]
        head, body, adapter, cfg = metadata(original, self.locales)
        if isinstance(adapter, LoveMoneyChineseText):
            adapter = RecoveredChineseText()
        return raw[:len(head)], body, adapter, cfg


class RecoveredLocalePackage(LoveMoneyLocalizedPackage):
    codec_id = 'vn_unity_container:love-money-zh-recovered'
    variant = 'love-money-zh-two-stock-rows-v1'
    locales = frozenset(('zh-Hans',))

    def __init__(self, cancellation=None):
        self.choices = {'zh-Hans': RecoveredStoryUI(cancellation)}

    def adapter(self, config, context):
        _, native, cfg = super().adapter(config, context)
        return b'Z', native, cfg
