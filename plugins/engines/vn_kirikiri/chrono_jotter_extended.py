"""Fenced Chrono Jotter handling of the native anonymous-speaker macro."""
# SPDX-License-Identifier: GPL-3.0-only
from collections.abc import Mapping
from dataclasses import replace
import re

from scriptneko.sdk import FormatError

from .chrono_jotter import ChronoJotterKag, INLINE_CONTROL
from .scenario import KagScenario


VARIANT = 'chrono-exact-anonymous-kag-v2'
FORMAT = 'vn_kirikiri:chrono-jotter-anonymous-kag'
CALL = re.compile(r'(?m)^([ \t]*)@？(?:[ \t]+face=(?:"[A-Za-z0-9_.-]+"|[A-Za-z0-9_.-]+))?[ \t]*(?=\r?$)')


class ExtendedChronoJotterKag(ChronoJotterKag):
    format_id = FORMAT

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT, 'encoding': 'utf-16-le'}:
            raise FormatError('config', 'Select the exact anonymous-speaker UTF-16LE dialect')

    def _decode(self, raw, encoding):
        text, native, bom = KagScenario._decode(raw, encoding)
        # Preserve every offset in the lexical pass. The second character is
        # non-ASCII and the only difference; the original snapshot is restored
        # before it escapes parse(). Only this exact macro family is admitted.
        safe = CALL.sub(lambda m: m[0][:len(m[1])+1] + '_' + m[0][len(m[1])+2:], text)
        return safe, native, bom

    def parse(self, raw, config):
        doc = super().parse(raw, config)
        text, _, _ = KagScenario._decode(raw, 'utf-16-le')
        lines = text.splitlines()
        units = []
        for unit in doc.units:
            line = int(unit.key.split('-')[1]) - 1
            # The source deliberately hides this character's identity. Keep
            # the authored placeholder, with no inferred character name.
            anonymous = (
                line
                and CALL.fullmatch(lines[line - 1])
                and '[' not in INLINE_CONTROL.sub('', lines[line]).replace('[[', '')
            )
            units.append(replace(unit, speaker='？') if anonymous else unit)
        return replace(doc, units=tuple(units), state=replace(doc.state, text=text))
