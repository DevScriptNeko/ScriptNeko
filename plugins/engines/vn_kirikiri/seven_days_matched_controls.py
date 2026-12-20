# SPDX-License-Identifier: GPL-3.0-only
"""Bounded KAG display literals alongside identical routing and conditional tags."""
from collections.abc import Mapping
from dataclasses import replace
import re

from .scenario import MAX_UNITS
from .seven_days import SPEAKER, Span, literal
from scriptneko.sdk import FormatError, Unit

from .seven_days_guarded_lines import DISPLAY_TAG, EXPRESSION_TAG, JAPANESE_LETTERS, available_guard_lines
from .seven_days_guarded_sound import CONFIG as SOUND_CONFIG, SevenDaysSoundGuardedLines


ID = 'vn_kirikiri:seven-days-en-matched-control-lines'
CONFIG = {'variant': 'seven-days-en-matched-control-lines-v1'}
BRANCH_LINES = 4
TERMINAL_CALL = re.compile(
    r'(?P<display>[^\[\]\r\n]{1,8192})'
    r'(?P<command>\[call storage=(?P<storage>[^\s\[\]"\\/]{1,140}\.ks)'
    r' target=(?P<target>\*[^\s\[\]"\\]{1,140})\])[ \t]*'
)
CONDITION_COMMAND = re.compile(
    r'\[(?:(?P<op>if|eval) exp=(?:"[^"\[\]\\\r\n]{1,256}"|[^\s"\[\]\\\r\n]{1,180})|'
    r'(?P<delimiter>else|endif))\]'
)
TAG = re.compile('(?:'+DISPLAY_TAG.pattern+'|'+CONDITION_COMMAND.pattern+')')


def outer_language_branches(lines, opener):
    first = opener+1
    boundary = None
    for index in range(first,min(len(lines),first+2*BRANCH_LINES+2)):
        token = lines[index].strip()
        if token == '[else]':
            if boundary is not None or not 0 < index-first <= BRANCH_LINES:
                return None
            boundary = index
        elif token == '[endif]':
            if boundary is None or not 0 < index-boundary-1 <= BRANCH_LINES:
                return None
            return range(first,boundary),range(boundary+1,index)
    return None


def display_segment(value, position):
    stripped = value.strip(' \t')
    if not stripped:
        return ()
    if not literal(stripped):
        return None
    first = position+len(value)-len(value.lstrip(' \t'))
    return first,first+len(stripped),stripped


def matched_call(lines, english, japanese):
    if len(english)!=1 or len(japanese)!=1:
        return None
    original, alternate = (
        TERMINAL_CALL.fullmatch(lines[number].rstrip('\r\n'))
        for number in (english.start,japanese.start)
    )
    if original is None or alternate is None or original['command']!=alternate['command']:
        return None
    span = display_segment(original['display'],original.start('display'))
    if span and JAPANESE_LETTERS.search(alternate['display']):
        return english.start,span
    return None


def conditional_branch(lines, indices):
    control, stack, spans = [], [], []
    has_conditional = False
    for index in indices:
        line = lines[index].rstrip('\r\n')
        if line.lstrip().startswith(('@','*',';')):
            return None
        position = 0
        for match in (*TAG.finditer(line),None):
            end = match.start() if match else len(line)
            span = display_segment(line[position:end],position)
            if span is None:
                return None
            if span:
                spans.append((index,span))
            if match is None:
                break
            command = match[0]
            logic = CONDITION_COMMAND.fullmatch(command)
            if logic:
                control.append(command)
                op = logic['op'] or logic['delimiter']
                if op=='if':
                    has_conditional = True
                    stack.append(False)
                elif op=='else':
                    if not stack or stack[-1]:
                        return None
                    stack[-1] = True
                elif op=='endif':
                    if not stack:
                        return None
                    stack.pop()
            elif EXPRESSION_TAG.fullmatch(command):
                control.append(command)
            position = match.end()
    if stack or not has_conditional:
        return None
    return control,spans


def candidate_display(lines, opener):
    branches = outer_language_branches(lines,opener)
    if branches is None:
        return None
    english,japanese = branches
    call = matched_call(lines,english,japanese)
    if call is not None:
        return 'call',(call,)
    source,alternate = (conditional_branch(lines,indices) for indices in (english,japanese))
    if not source or not alternate or source[0]!=alternate[0]:
        return None
    if not source[1] or not any(JAPANESE_LETTERS.search(span[2]) for _,span in alternate[1]):
        return None
    return 'conditional',source[1]


class SevenDaysMatchedControlLines(SevenDaysSoundGuardedLines):
    format_id = ID

    def validate_config(self, config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise FormatError('config','Select the explicit Seven Days matched-control variant')

    def parse(self, raw, config):
        self.validate_config(config)
        original = SevenDaysSoundGuardedLines().parse(raw,SOUND_CONFIG)
        lines = raw[2:].decode('utf-16-le').splitlines(keepends=True)
        offsets = []
        offset = 0
        for line in lines:
            offsets.append(offset)
            offset += len(line)
        existing = {int(unit.key.split('-',2)[1])-1 for unit in original.units}
        additions = []
        for opener in available_guard_lines(lines):
            if opener+1 in existing:
                continue
            display = candidate_display(lines,opener)
            if display is None:
                continue
            category,spans = display
            if any(line in existing for line,_ in spans):
                continue
            witness = SPEAKER.fullmatch(lines[opener-1].strip()) if opener else None
            for ordinal,(line,(first,last,value)) in enumerate(spans):
                key = f'line-{line+1}-matching-{category}-{ordinal}'
                additions.append((Span(key,offsets[line]+first,offsets[line]+last),
                                  Unit(key,value,speaker=witness[1] if witness else None)))
        if len(original.units)+len(additions)>MAX_UNITS:
            raise FormatError('limit','Scenario contains too many editable spans')
        rows = sorted((*zip(original.state,original.units),*additions),key=lambda row:row[0].first)
        return replace(original,format_id=ID,state=tuple(span for span,_ in rows),
                       units=tuple(replace(unit,order=number) for number,(_,unit) in enumerate(rows)))
