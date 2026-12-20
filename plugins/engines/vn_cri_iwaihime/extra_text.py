# SPDX-License-Identifier: GPL-3.0-only
"""Exact direct, alternate-window and history language fields for Iwaihime."""

from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import re

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError
from . import dialogue, lzss, scenario_package as scenario


FORMAT = 'vn_cri_iwaihime:message-table-with-history'
PACKAGE = 'vn_cri_iwaihime:scenario-with-history'
DOC = {'variant': 'iwaihime-steam-locale-offset-table-with-history-v1'}
CONFIG = {'variant': 'iwaihime-steam-multilingual-scenario-with-history-v1'}
NAME = 'scenario/messages.iwaihime-history'
SCRIPT_DIGEST = bytes.fromhex('21c6283f4754594e679b4afccf1e7a487652f547b4d7190fc1951a1f40e8340f')
EXTRA_LIMIT = 500

FAMILIES = (
    ('direct', re.compile(rb'\x45\xff\xff..(..)\x00\x00(?=\x10\x9c\x80|\x51\x05\x00)', re.S)),
    ('window', re.compile(rb'\x85\x46\x00(..)\x00\x00', re.S)),
    ('history', re.compile(rb'\x86(?:\x01\x00\xff\xff|\x02\x00..)(..)\x00\x00', re.S)),
)
EXPECTED = {
    'direct': frozenset((1644, 1653, 3377, 3538, 4420, 4427, 4445, 4467, 4530, 5227, 5552, 5575,
                         7302, 7303, 7304, 8823, 8843, 8849, 9051, 9544, 10351, 10366, 10925, 11819,
                         11909, 11911, 12829, 16185, 17003, 17014, 17018)),
    'window': frozenset((9669, 9671, 13821, 14639, 14671, 14890, 15744, 15750, 16127, 17375, 17376,
                         18171, 18173, 18251, 18252, 18253, 18254, 18255, 18256, 18257, 18846, 19287,
                         19289, 19291, 20119, 20121, 20322)),
    'history': frozenset((9670, 9672, 13822, 14640, 14672, 14891, 15745, 15751, 16128, 18172, 18174,
                          18239, 18240, 18241, 18242, 18243, 18244, 18245, 18246, 18247, 18248, 18249,
                          18250, 18847, 19288, 19290, 19292, 20120, 20122, 20323)),
}
EXTRA = frozenset().union(*EXPECTED.values())


def linked_fields(packed):
    if sha256(packed).digest() != SCRIPT_DIGEST:
        scenario.fail('variant', 'Iwaihime alternate text offsets require the pinned scenario revision')
    native = lzss.unpack(packed)
    links = dict(dialogue.script_links(packed))
    for label, pattern in FAMILIES:
        actual = {dialogue.word(match[1]) for match in pattern.finditer(native)}
        if not EXPECTED[label] <= actual or EXPECTED[label] & links.keys():
            scenario.fail('variant', 'Iwaihime alternate native text operands no longer match the pinned edition')
    links.update(dict.fromkeys(EXTRA))
    return tuple(sorted(links.items()))


class IwaihimeHistoryMessages:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != DOC:
            dialogue.fail('config', 'Select the exact Iwaihime text and history projection')

    def parse(self, raw, config):
        self.validate_config(config)
        # The public projection is sorted, but legacy project units retain
        # original order. Publish the extension after existing dialogue keys.
        original = dialogue.IwaihimeMessageTable().parse(raw, {'variant': dialogue.VARIANT})
        base, extended = [], []
        for unit in original.units:
            (extended if int(unit.key[8:]) in EXTRA else base).append(unit)
        if len(extended) != len(EXTRA):
            dialogue.fail('variant', 'Expected all exact Iwaihime alternate and history fields')
        units = tuple(replace(unit, order=position) for position, unit in enumerate((*base, *extended)))
        return replace(original, format_id=FORMAT, units=units)

    def render(self, document, translations, config):
        self.validate_config(config)
        baseline = self.parse(document.raw, config)
        if baseline != document or not isinstance(translations, Mapping):
            dialogue.fail('conflict', 'Iwaihime text and history snapshot is inconsistent')
        originals = {unit.key: unit.source for unit in baseline.units}
        if translations.keys() - originals.keys():
            dialogue.fail('key', 'Unknown Iwaihime source message')
        prefix, _, encoding, _ = dialogue.unwrap(document.raw)
        for key, text in translations.items():
            if int(key[8:]) in EXTRA and text != originals[key]:
                try:
                    if type(text) is str and len(text.encode(encoding)) > EXTRA_LIMIT:
                        dialogue.fail('limit', 'Alternate Iwaihime text is limited to 500 encoded bytes', key)
                except UnicodeError as error:
                    raise FormatError('encoding', 'The translation cannot be represented in this native language slot', key) from error
        old_codec = dialogue.IwaihimeMessageTable()
        old_snapshot = old_codec.parse(document.raw, {'variant': dialogue.VARIANT})
        result = old_codec.render(old_snapshot, translations, {'variant': dialogue.VARIANT})
        if result[:len(prefix)] != prefix:
            dialogue.fail('conflict', 'Iwaihime native text routes changed during export')
        return result


class IwaihimeHistoryPackage(scenario.IwaihimeScenario):
    codec_id = PACKAGE

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            scenario.fail('config', 'Select the pinned Iwaihime scenario and history layout')

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        if set(sources) != set(scenario.SOURCES):
            scenario.fail('sources', 'Select the original script and its four native language streams')
        raw = {name: scenario.bounded(sources[name]) for name in scenario.SOURCES}
        locale = context.source_locale
        selected = scenario.LANGUAGES[dialogue.LOCALES[locale][0]]
        try:
            links = linked_fields(raw[scenario.SCRIPT])
            view = dialogue.projection(raw[selected], links, locale)
            IwaihimeHistoryMessages().parse(view, DOC)
            for name in scenario.LANGUAGES:
                dialogue.language(raw[name])
        except FormatError as error:
            raise GameAssetError(error.diagnostic.code, 'Invalid Iwaihime native text and history data') from error
        state = scenario.Snapshot(locale, selected, tuple(sha256(raw[name]).digest() for name in scenario.SOURCES), links)
        return ArchiveIndex(self.codec_id, (ArchiveMember(scenario.KEY, NAME, len(view)),), state)

    def checked(self, sources, index, config, context):
        checked = self.inspect(sources, config, context=context)
        if checked != index:
            scenario.fail('snapshot', 'Iwaihime native alternate text source snapshot changed')
        raw = {name: scenario.bounded(sources[name]) for name in scenario.SOURCES}
        state = checked.state
        return raw, dialogue.projection(raw[state.selected], state.links, state.locale)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        raw, original = self.checked(sources, index, config, context)
        if set(outputs) != set(scenario.SOURCES) or set(replacements) - {scenario.KEY}:
            scenario.fail('sources', 'Iwaihime native export requires the original full source group')
        if scenario.KEY in replacements:
            edited = scenario.bounded(replacements[scenario.KEY])
            codec = IwaihimeHistoryMessages()
            try:
                baseline, current = (codec.parse(payload, DOC) for payload in (original, edited))
                if tuple((u.key, u.speaker) for u in baseline.units) != tuple((u.key, u.speaker) for u in current.units):
                    scenario.fail('metadata', 'Replacement changed original Iwaihime message identities or speaker links')
                changes = {before.key: after.source for before, after in zip(baseline.units, current.units, strict=True)
                           if before.source != after.source}
                if codec.render(baseline, changes, DOC) != edited:
                    scenario.fail('metadata', 'Replacement changed data outside the pinned Iwaihime text fields')
                raw[index.state.selected] = dialogue.unwrap(edited)[-1]
            except FormatError as error:
                raise GameAssetError(error.diagnostic.code, 'Invalid Iwaihime native text and history replacement') from error
        for name in scenario.SOURCES:
            scenario.write(outputs[name], raw[name])
