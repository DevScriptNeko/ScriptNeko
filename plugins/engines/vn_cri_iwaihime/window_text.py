# SPDX-License-Identifier: GPL-3.0-only
"""Iwaihime special-window dialogue and its native source speaker labels."""

from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import re

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError
from . import dialogue, lzss, scenario_package as scenario
from .extra_text import EXTRA, EXTRA_LIMIT, IwaihimeHistoryPackage, linked_fields


FORMAT = 'vn_cri_iwaihime:message-table-with-window-speakers'
PACKAGE = 'vn_cri_iwaihime:scenario-with-window-speakers'
DOC = {'variant': 'iwaihime-steam-locale-table-with-window-speakers-v1'}
CONFIG = {'variant': 'iwaihime-steam-scenario-with-window-speakers-v1'}
NAME = 'scenario/messages.iwaihime-window'
LABELS = {13041: 13040, 17354: 17353}
ALL_EXTRA = EXTRA | LABELS.keys()
PAIR = re.compile(rb'\x4f\x0d\x00\x01\x00\x47\x0d\x00(..)\x00\x00'
                  rb'\x44\x01\x00..\x59\x46\xff\xff..(..)\x00\x00', re.S)


def label_text(text):
    if ((text.startswith('[') and text.endswith(']'))
            or (text.startswith('【') and text.endswith('】'))):
        text = text[1:-1]
    if not text.strip() or not text.isprintable() or any(c in '[]【】' for c in text) or dialogue.CONTROL.search(text):
        dialogue.fail('speaker', 'Invalid authored Iwaihime special-window label')
    return text.strip()


class IwaihimeWindowMessages:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != DOC:
            dialogue.fail('config', 'Select pinned Iwaihime history and special-window text')

    def parse(self, raw, config):
        self.validate_config(config)
        old = dialogue.IwaihimeMessageTable().parse(raw, {'variant': dialogue.VARIANT})
        _, _, encoding, packed = dialogue.unwrap(raw)
        native = [text for section in dialogue.language(packed).tables for text in section.strings]
        try:
            labels = {key: label_text(native[index].decode(encoding)) for key, index in LABELS.items()}
        except UnicodeError as error:
            raise FormatError('encoding', 'Invalid original Iwaihime window speaker text') from error
        base, extended, windows = [], [], []
        for unit in old.units:
            index = int(unit.key[8:])
            if index in labels:
                windows.append(replace(unit, speaker=labels[index]))
            elif index in EXTRA:
                extended.append(unit)
            else:
                base.append(unit)
        if (len(extended), len(windows)) != (len(EXTRA), len(LABELS)):
            dialogue.fail('variant', 'Mandatory Iwaihime history or window fields are absent')
        units = tuple(replace(unit, order=pos) for pos, unit in enumerate((*base, *extended, *windows)))
        return replace(old, format_id=FORMAT, units=units)

    def render(self, document, translations, config):
        baseline = self.parse(document.raw, config)
        if baseline != document or not isinstance(translations, Mapping):
            dialogue.fail('conflict', 'Iwaihime native text snapshot is inconsistent')
        originals = {unit.key: unit.source for unit in baseline.units}
        if translations.keys() - originals.keys():
            dialogue.fail('key', 'Unknown Iwaihime native text field')
        _, _, encoding, _ = dialogue.unwrap(document.raw)
        for key, text in translations.items():
            if int(key[8:]) not in ALL_EXTRA or text == originals[key] or type(text) is not str:
                continue
            try:
                if len(text.encode(encoding)) > EXTRA_LIMIT:
                    dialogue.fail('limit', 'Iwaihime supplemental text exceeds its native encoded byte limit', key)
            except UnicodeError as error:
                raise FormatError('encoding', 'The translation cannot be represented in this native language slot', key) from error
        codec = dialogue.IwaihimeMessageTable()
        old = codec.parse(document.raw, {'variant': dialogue.VARIANT})
        return codec.render(old, translations, {'variant': dialogue.VARIANT})


class IwaihimeWindowPackage(IwaihimeHistoryPackage):
    codec_id = PACKAGE

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            scenario.fail('config', 'Select precisely scoped Iwaihime window and history scenario')

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        if set(sources) != set(scenario.SOURCES):
            scenario.fail('sources', 'Select the original scenario and its four locale files')
        files = {name: scenario.bounded(sources[name]) for name in scenario.SOURCES}
        locale = context.source_locale
        selected = scenario.LANGUAGES[dialogue.LOCALES[locale][0]]
        try:
            original = files[scenario.SCRIPT]
            links = dict(linked_fields(original))
            found = {(dialogue.word(hit[2]), dialogue.word(hit[1])) for hit in PAIR.finditer(lzss.unpack(original))}
            if not LABELS.items() <= found or LABELS.keys() & links.keys():
                scenario.fail('variant', 'The Iwaihime authored window label/message sequence is absent')
            links.update(dict.fromkeys(LABELS))
            links = tuple(sorted(links.items()))
            view = dialogue.projection(files[selected], links, locale)
            IwaihimeWindowMessages().parse(view, DOC)
            for name in scenario.LANGUAGES:
                dialogue.language(files[name])
        except FormatError as error:
            raise GameAssetError(error.diagnostic.code, 'Invalid Iwaihime additional window text') from error
        state = scenario.Snapshot(locale, selected, tuple(sha256(files[name]).digest() for name in scenario.SOURCES), links)
        return ArchiveIndex(PACKAGE, (ArchiveMember(scenario.KEY, NAME, len(view)),), state)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        raw, original = self.checked(sources, index, config, context)
        if set(outputs) != set(scenario.SOURCES) or set(replacements) - {scenario.KEY}:
            scenario.fail('sources', 'Iwaihime window export requires the original native group')
        if scenario.KEY in replacements:
            candidate = scenario.bounded(replacements[scenario.KEY])
            codec = IwaihimeWindowMessages()
            try:
                old, new = (codec.parse(payload, DOC) for payload in (original, candidate))
                if tuple((u.key, u.speaker) for u in old.units) != tuple((u.key, u.speaker) for u in new.units):
                    scenario.fail('metadata', 'Iwaihime window export changed unit identities')
                edits = {x.key: y.source for x, y in zip(old.units, new.units, strict=True) if x.source != y.source}
                if codec.render(old, edits, DOC) != candidate:
                    scenario.fail('metadata', 'Iwaihime window export changed data beyond allowed native fields')
                raw[index.state.selected] = dialogue.unwrap(candidate)[-1]
            except FormatError as error:
                raise GameAssetError(error.diagnostic.code, 'Invalid Iwaihime window text replacement') from error
        for name in scenario.SOURCES:
            scenario.write(outputs[name], raw[name])
