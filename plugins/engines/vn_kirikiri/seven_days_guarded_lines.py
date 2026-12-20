# SPDX-License-Identifier: GPL-3.0-only
"""Conservative literals in paired native English/Japanese KAG blocks."""
from collections.abc import Mapping
from dataclasses import replace
import re

from .scenario import MAX_UNITS
from .seven_days import CONDITION, SPEAKER, Span, literal
from .seven_days_choices import (
    CONFIG as CHOICE_CONFIG, SevenDaysEnglishChoices,
)
from scriptneko.sdk import FormatError, Unit


ID = 'vn_kirikiri:seven-days-en-guarded-lines'
CONFIG = {'variant': 'seven-days-en-guarded-lines-v1'}
MAX_BRANCH_LINES = 4
# KAG display/pause commands, plus stock quote and graphics-clear macros
# already admitted by the preceding English codec. Arguments stay frozen.
EXPRESSION_PATTERN = r'\[emb exp=(?:"[^"\[\]\\\r\n]{1,160}"|[^\s"\[\]\\\r\n]{1,120})\]'
EXPRESSION_TAG = re.compile(EXPRESSION_PATTERN)
DISPLAY_TAG = re.compile(
    r'\[(?:r|l|p|c|cm|clearsg|\u300c|\u300d|\u300e|\u300f|wait time=(?:[0-9]{1,6}|"[0-9]{1,6}"))\]'
    + '|' + EXPRESSION_PATTERN
)
JAPANESE_LETTERS = re.compile(r'[\u3041-\u30fa\u3400-\u9fff]')
MODE = re.compile(r'(?:\[(?P<tag>iscript|endscript|macro|endmacro|ignore|endignore)(?:\s[^\[\]]*)?\]|'
                  r'@(?P<command>iscript|endscript|macro|endmacro|ignore|endignore)(?:\s.*)?)')
ENTER = {'iscript': 'endscript', 'macro': 'endmacro', 'ignore': 'endignore'}


def available_guard_lines(lines):
    # TJS, ignored blocks and custom macro declarations may have their own
    # grammar. Never interpret their contents as a display statement.
    contexts = []
    for index, line in enumerate(lines):
        token = line.strip()
        control = MODE.fullmatch(token)
        if control:
            name = control['tag'] or control['command']
            if contexts and contexts[-1] == name:
                contexts.pop()
            elif name in ENTER:
                contexts.append(ENTER[name])
        elif not contexts and token == CONDITION:
            yield index


def display_spans(line):
    text = line.rstrip('\r\n')
    if text.lstrip().startswith(('@', ';', '*')):
        return None
    spans = []
    cursor = 0
    commands = [*DISPLAY_TAG.finditer(text), None]
    for command in commands:
        end = command.start() if command else len(text)
        raw = text[cursor:end]
        value = raw.strip(' \t')
        if value:
            if not literal(value):
                return None
            start = cursor + len(raw) - len(raw.lstrip(' \t'))
            spans.append((start, start+len(value), value))
        if command:
            cursor = command.end()
    return spans


def paired_display(lines, opener):
    branches = [[], []]
    for index in range(opener+1, min(len(lines), opener+2*MAX_BRANCH_LINES+3)):
        line = lines[index]
        token = line.strip()
        if token == '[else]' and branches[0] and not branches[1]:
            branch = branches[1]
            # An empty marker distinguishes an empty branch from no [else].
            branch.append((index, []))
        elif token == '[endif]':
            if not branches[1] or len(branches[1]) == 1:
                return None
            english, alternate = branches
            # The branch must print the same sequence of dynamic values in
            # the same order. Neither their expressions nor attributes are
            # exposed as translation units.
            args = [tuple(EXPRESSION_TAG.findall(''.join(lines[i] for i, _ in branch)))
                    for branch in branches]
            if args[0] != args[1]:
                return None
            if not any(spans for _, spans in english):
                return None
            if not any(JAPANESE_LETTERS.search(value) for _, spans in alternate for _, _, value in spans):
                return None
            return english
        else:
            branch = branches[1] if branches[1] else branches[0]
            limit = MAX_BRANCH_LINES + (branch is branches[1])
            if len(branch) >= limit:
                return None
            spans = display_spans(line)
            if spans is None:
                return None
            branch.append((index, spans))
    return None


class SevenDaysGuardedLines(SevenDaysEnglishChoices):
    format_id = ID

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError('config', 'Select the explicit Seven Days paired display variant')

    def parse(self, raw, config):
        self.validate_config(config)
        original = SevenDaysEnglishChoices().parse(raw, CHOICE_CONFIG)
        lines = raw[2:].decode('utf-16-le').splitlines(keepends=True)
        offsets = []
        next_offset = 0
        for line in lines:
            offsets.append(next_offset)
            next_offset += len(line)
        old_lines = {int(unit.key.split('-', 2)[1])-1 for unit in original.units}
        new_rows = []
        for index in available_guard_lines(lines):
            if index+1 in old_lines:
                continue
            english = paired_display(lines, index)
            if not english or any(line in old_lines for line, _ in english):
                continue
            match = SPEAKER.fullmatch(lines[index-1].strip()) if index else None
            speaker = match[1] if match else None
            for line, spans in english:
                for part, (first, last, value) in enumerate(spans):
                    key = f'line-{line+1}-guarded-{part}'
                    span = Span(key, offsets[line]+first, offsets[line]+last)
                    new_rows.append((span, Unit(key, value, speaker=speaker)))
        if len(original.units)+len(new_rows) > MAX_UNITS:
            raise FormatError('limit', 'Scenario contains too many editable spans')
        all_rows = sorted((*zip(original.state, original.units), *new_rows),
                          key=lambda row: row[0].first)
        return replace(original, format_id=ID, state=tuple(span for span, _ in all_rows),
                       units=tuple(replace(unit, order=i) for i, (_, unit) in enumerate(all_rows)))
