# SPDX-License-Identifier: GPL-3.0-only
"""Locally tagged WEE TextAsset XML literals using the existing strict grammar."""
from collections.abc import Mapping
from dataclasses import dataclass
import re

from scriptneko.sdk import Document, FormatError

from .format import VARIANT as LEGACY, WeeXmlFormat
from .textasset_v17 import decode, encode


FORMAT = 'vn_unity_wee_xml:hd-locale-rows'
CONFIG = {'variant': 'wee-hd-unity2018-explicit-locale-rows-v1'}
MARKER = re.compile(r'(<document script="[^"<>]{1,4096}" lang=")(en|ja|fr)(">)')


@dataclass(frozen=True)
class Witness:
    locale: str
    position: int


class WeeHdLocaleRows:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.base = WeeXmlFormat(cancellation)

    def parse_with_cancellation(self, raw, config, cancellation):
        return type(self)(cancellation).parse(raw, config)

    def render_with_cancellation(self, document, translations, config, cancellation):
        return type(self)(cancellation).render(document, translations, config)

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError('config', 'Expected the exact WEE HD locale variants')

    @staticmethod
    def normalize(raw):
        container = decode(raw)
        marker = MARKER.search(container.text, 0, 8192)
        if not marker:
            raise FormatError('variant', 'Expected the exact WEE HD authored locale marker')
        loc = marker.group(2)
        start, end = marker.span(2)
        witness = Witness(loc, start)
        variant = {'variant': LEGACY, 'unity_version': '2018.4.36f1', 'language': 'en' if loc == 'fr' else loc}
        if loc == 'fr':
            raw = encode(container, container.text[:start] + 'en' + container.text[end:])
        return raw, witness, variant

    def parse(self, raw, config):
        self.validate_config(config)
        normalized, witness, variant = self.normalize(raw)
        original = self.base.parse(normalized, variant)
        return Document(FORMAT, raw, original.units, witness)

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or document.format_id != FORMAT or document != self.parse(document.raw, config):
            raise FormatError('snapshot', 'Expected the original WEE HD locale projection')
        normalized, witness, variant = self.normalize(document.raw)
        original = self.base.parse(normalized, variant)
        if not isinstance(translations, Mapping) or len(translations) > len(original.units):
            raise FormatError('mapping', 'Targets require a bounded WEE HD mapping')
        targets = {}
        for key, value in translations.items():
            if type(key) is not str or key in targets or len(targets) >= len(original.units):
                raise FormatError('mapping', 'Invalid or duplicate WEE HD translation key')
            targets[key] = value
        before = {unit.key: unit.source for unit in original.units}
        for key, value in targets.items():
            if type(value) is str and value != before.get(key) and value.lstrip().startswith((';', '*')):
                raise FormatError('controls', 'Text edits cannot introduce a WEE HD directive marker')
        raw = self.base.render(original, targets, variant)
        if raw == normalized:
            return document.raw
        if witness.locale != 'fr':
            return raw
        edited = decode(raw)
        start, end = witness.position, witness.position + 2
        if edited.text[start:end] != 'en':
            raise FormatError('verification', 'Expected the original location of the locale marker')
        native = encode(edited, edited.text[:start] + 'fr' + edited.text[end:])
        fresh = self.parse(native, config)
        if fresh.state != witness or fresh.units != self.base.parse(raw, variant).units:
            raise FormatError('verification', 'Edited French XML changed its native projection')
        return native
