"""Plain Chrono Jotter KAG with explicitly adjacent speaker macros.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import replace
import re

from scriptneko.sdk import FormatError

from .scenario import KagScenario

VARIANT = 'chrono-adjacent-speaker-v1'
FORMAT = 'vn_kirikiri:chrono-jotter-kag'
SPEAKER_CALL = re.compile(
    r'@(ibuki|yoruno|inndou|toyama|takei|asakura|koitsumi|sakura)'
    r'(?:[ \t]+(?:face|layer)=(?:"[A-Za-z0-9_.-]+"|[A-Za-z0-9_.-]+))*[ \t]*'
)
INLINE_CONTROL = re.compile(r'\[(?:w|lr|r)\]')


class ChronoJotterKag(KagScenario):
    format_id = FORMAT

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT, 'encoding': 'utf-16-le'}:
            raise FormatError('config', 'Select the exact Chrono Jotter UTF-16LE scenario variant')

    def parse(self, raw, config):
        doc = super().parse(raw, config)
        lines = doc.state.text.splitlines()
        speakers = {}
        for unit in doc.units:
            line = int(unit.key.split('-')[1]) - 1
            if not line or line in speakers:
                continue
            match = SPEAKER_CALL.fullmatch(lines[line - 1].lstrip(' \t'))
            body = INLINE_CONTROL.sub('', lines[line]).replace('[[', '')
            if match and '[' not in body:
                speakers[line] = match[1]
        units = tuple(
            replace(unit, speaker=speakers.get(int(unit.key.split('-')[1]) - 1))
            for unit in doc.units
        )
        return replace(doc, units=units)
