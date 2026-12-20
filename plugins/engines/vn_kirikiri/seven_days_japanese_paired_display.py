# SPDX-License-Identifier: GPL-3.0-only
"""Provisional adapter for the Japanese side of the confirmed paired display blocks."""
from collections.abc import Mapping

from .scenario import KagScenario, MAX_BYTES, MAX_UNITS
from .seven_days import SPEAKER, SevenDaysEnglish, Span
from .seven_days_guarded_lines import EXPRESSION_TAG, available_guard_lines, display_spans
from .seven_days_matched_controls import outer_language_branches
from scriptneko.sdk import Document, FormatError, Unit


FORMAT = 'vn_kirikiri:seven-days-ja-paired-display'
CONFIG = {'variant':'seven-days-ja-paired-display-v1'}


class SevenDaysJapanesePairedDisplay(SevenDaysEnglish):
    format_id = FORMAT

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise FormatError('config','Select the exact Seven Days Japanese paired display scope')

    def parse(self,raw,config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw)>MAX_BYTES or not raw.startswith(b'\xff\xfe'):
            raise FormatError('encoding','Expected a bounded UTF-16LE BOM scenario')
        text,_,_ = KagScenario._decode(raw,'utf-16-le')
        if any(char in text for char in '\v\f\x85\u2028\u2029'):
            raise FormatError('syntax','Unsupported scenario line delimiter')
        lines = text.splitlines(keepends=True)
        positions, offset = [], 0
        for row in lines:
            positions.append(offset)
            offset += len(row)
        spans, units = [], []
        for opener in available_guard_lines(lines):
            branches = outer_language_branches(lines,opener)
            if branches is None:
                continue
            alternate = branches[1]
            displays = tuple([display_spans(lines[index]) for index in branch] for branch in branches)
            expressions = tuple(EXPRESSION_TAG.findall(''.join(lines[index] for index in branch))
                                for branch in branches)
            if (expressions[0]!=expressions[1] or any(None in side or not any(side) for side in displays)):
                continue
            speaker = SPEAKER.fullmatch(lines[opener-1].strip()) if opener else None
            # Expose only already confirmed typed display commands. Dynamic
            # expressions, ruby-bearing rows and language branch controls stay stock.
            for index,projected in zip(alternate,displays[1],strict=True):
                for position,(first,last,value) in enumerate(projected):
                    if len(units)>=MAX_UNITS:
                        raise FormatError('limit','Scenario contains too many editable spans')
                    key = f'line-{index+1}-ja-{position}'
                    spans.append(Span(key,positions[index]+first,positions[index]+last))
                    units.append(Unit(key,value,speaker=speaker[1] if speaker else None,order=len(units)))
        return Document(FORMAT,raw,tuple(units),tuple(spans))
