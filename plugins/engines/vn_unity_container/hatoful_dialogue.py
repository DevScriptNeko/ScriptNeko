"""Hatoful Boyfriend marked text with explicit source speaker labels.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import replace
import re

from scriptneko.sdk import Document, FormatError

from .marked_textasset import MarkedTextAsset, VARIANT as MARKED, controls
from .snapshot import same

ID = 'vn_unity_container:hatoful-speaker-text'
VARIANT = 'hatoful-marked-speaker-utf8-v1'
NATIVE_CONFIG = {'variant': MARKED, 'unity_version': '5.3.4f1', 'marker_prefixes': ['otome', 'bbl']}
ROLE = re.compile(r'[A-Za-z][A-Za-z0-9 -]{0,64}')
VARIABLE = re.compile(r'(%(?:dmg[1-3]|pow)%)')


def speaker(marker):
    fields = marker[1:-1].split(':')
    if (len(fields) not in (4, 5) or fields[0] not in ('otome', 'bbl')
            or not fields[-1].isascii() or not fields[-1].isdigit()):
        return None
    role = fields[-2]
    if role == '$namef':
        return role
    return role if role != 'NARATOR' and ROLE.fullmatch(role) else None


class HatofulDialogue:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    def __init__(self):
        self.native = HatofulMarkedText()

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            raise FormatError('config', 'Select the explicit Hatoful Boyfriend marked speaker variant')

    def parse(self, raw, config):
        self.validate_config(config)
        native = self.native.parse(raw, NATIVE_CONFIG)
        units = tuple(replace(unit, speaker=speaker(span.marker))
                      for unit, span in zip(native.units, native.state.spans, strict=True))
        return Document(ID, raw, units, native.state)

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            raise FormatError('contract', 'Expected an inspected Hatoful Boyfriend dialogue')
        original = self.parse(document.raw, config)
        if not same(original, document):
            raise FormatError('snapshot', 'Hatoful dialogue differs from its native projection')
        inner = self.native.parse(original.raw, NATIVE_CONFIG)
        output = self.native.render(inner, translations, NATIVE_CONFIG)
        after = self.parse(output, config)
        if [(u.key, u.speaker) for u in after.units] != [(u.key, u.speaker) for u in original.units]:
            raise FormatError('projection', 'Hatoful Boyfriend edit changed its original source roles')
        return output


class HatofulMarkedText(MarkedTextAsset):
    @staticmethod
    def _controls(text):
        pieces = VARIABLE.split(text)
        result = list(controls(pieces[0]))
        for variable, literal in zip(pieces[1::2], pieces[2::2], strict=True):
            result.append(variable)
            result.extend(controls(literal))
        return tuple(result)
