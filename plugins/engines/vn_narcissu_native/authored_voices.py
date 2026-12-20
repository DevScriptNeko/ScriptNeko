# SPDX-License-Identifier: GPL-3.0-only
"""Exact source-backed voice-role projection for separately quoted dialogue."""

from dataclasses import replace
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType
import json

from scriptneko.sdk import FormatError

from .bounded_literals import CompleteScriptLiterals


FORMAT = 'vn_narcissu_native:authored-quote-voice-roles'


@lru_cache(maxsize=1)
def voice_scope():
    with Path(__file__).with_name('authored_voices.json').open('rb') as file:
        raw = file.read(100_001)
    if len(raw) > 100_000 or sha256(raw.replace(b'\r\n',b'\n')).hexdigest() != '84deacb1595f66e0102f572e30206c663438a59885436a1344aa867544706226':
        raise FormatError('metadata','Narcissu exact authored voice-role scope changed')
    return MappingProxyType({locale:MappingProxyType(rows) for locale,rows in json.loads(raw).items()})


class AuthoredQuoteVoiceRoles:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    def parse(self, raw, config):
        document = CompleteScriptLiterals().parse(raw,config)
        roles = voice_scope()[config['source_locale']]
        # The original source grammar pins every native command, cue, and
        # section boundary before the audited, immutable line IDs are applied.
        units = tuple(replace(unit,speaker=roles.get(unit.key.split('-')[1])) if unit.key.startswith('line-') else unit
                      for unit in document.units)
        return replace(document,format_id=FORMAT,units=units)

    def render(self, document, translations, config):
        if self.parse(document.raw,config) != document:
            raise FormatError('snapshot','Original Narcissu authored speaker projection changed')
        codec = CompleteScriptLiterals()
        return codec.render(codec.parse(document.raw,config),translations,config)
