# SPDX-License-Identifier: GPL-3.0-only
"""Prefer a native script display label while preserving its markup on export."""
from collections.abc import Mapping
from dataclasses import replace
import re

from scriptneko.sdk import Diagnostic, FormatError
from .script import _literal, _same
from .summer_story import CONFIG, PREFIX_SIZE, PLAIN, SummerDialogue, SummerStory


ID = 'vn_luca:summer-rb-english-display-labels'
PACKAGE = 'vn_luca:summer-rb-display-linked-story'
VARIANT = {'variant': 'summer-rb-1.4.2.1-display-en'}
LABEL = re.compile(r'^@(?P<label>[^@\r\n$\\]{1,32})@(?P<body>[^@].*)$', re.S)


def label(text):
    matched = LABEL.fullmatch(text)
    if matched and matched['label'].isprintable() and any(char.isalpha() for char in matched['label']):
        return matched
    return None


def body_editable(text):
    return '@' not in text and _literal(text)


class SummerDisplayDialogue(SummerDialogue):
    format_id = ID

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != VARIANT:
            raise FormatError('config', 'Select the exact Summer Pockets native display labels variant')

    def parse(self, raw, config):
        self.validate_config(config)
        original = super().parse(raw, CONFIG)
        units, blocked = [], []
        for unit in original.units:
            found = label(unit.source) if '/op-036/' in unit.key else None
            if found:
                unit = replace(unit, speaker=found['label'])
            if _literal(unit.source) and not body_editable(found['body'] if found else unit.source):
                blocked.append(Diagnostic('unsupported_control', 'An unqualified name or inline marker must be retained',
                                          unit.key, 'warning'))
            units.append(unit)
        return replace(original, units=tuple(units), diagnostics=original.diagnostics + tuple(blocked))

    def render(self, document, translations, config):
        canonical = self.parse(document.raw, config)
        if not _same(document, canonical):
            raise FormatError('snapshot', 'Summer Pockets requires its original canonical display document')
        source = self.native.parse(document.raw[PREFIX_SIZE:], PLAIN)
        source_by_key = {unit.key: unit.source for unit in source.units}
        untouched, tagged = {}, {}
        if not isinstance(translations, Mapping):
            raise FormatError('text', 'Summer Pockets requires a text mapping')
        forbidden_keys = set(translations) - source_by_key.keys()
        if forbidden_keys:
            raise FormatError('unknown_key', 'Summer Pockets target names an absent field')
        for key, target in translations.items():
            old = source_by_key[key]
            authored = label(old) if '/op-036/' in key else None
            if target == old or authored is None:
                if target != old and type(target) is str and ('@' in old or '@' in target):
                    raise FormatError('unsupported_control', 'An unqualified native name or inline marker must be retained', key)
                untouched[key] = target
                continue
            changed = label(target) if type(target) is str else None
            if (not changed or old[:authored.start('body')] != target[:changed.start('body')]
                    or not body_editable(authored['body']) or not body_editable(changed['body'])):
                raise FormatError('unsupported_control', 'Retain the same display-name control and edit simple body text', key)
            tagged[key] = target
        rendered = bytearray(self.native.render(source, untouched, PLAIN))
        for span in source.state.spans:
            if span.key not in tagged:
                continue
            try:
                raw = tagged[span.key].encode(span.encoding, 'strict')
            except UnicodeError as error:
                raise FormatError('encoding', 'Summer Pockets targets require strict native Unicode', span.key) from error
            if len(raw) != span.end - span.start:
                raise FormatError('relocation_required', 'Keep the native encoded byte count including the name markup', span.key)
            rendered[span.start:span.end] = raw
        output = document.raw[:PREFIX_SIZE] + rendered
        verified = self.parse(output, config)
        expected = [(unit.key, translations.get(unit.key, unit.source), unit.speaker) for unit in canonical.units]
        if [(unit.key, unit.source, unit.speaker) for unit in verified.units] != expected:
            raise FormatError('structure', 'Summer Pockets edit changed source label or field identity')
        return output


class SummerDisplayStory(SummerStory):
    codec_id = PACKAGE

    def __init__(self):
        super().__init__()
        self.dialogue = SummerDisplayDialogue()

    def validate_config(self, config):
        self.dialogue.validate_config(config)

    def validate_context(self, config, *, context):
        self.validate_config(config)
        super().validate_context(CONFIG, context=context)
