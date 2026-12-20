# SPDX-License-Identifier: GPL-3.0-only
"""Exact KAG display literals in the remaining asymmetric gameplay cases."""

from collections.abc import Mapping
from dataclasses import replace
import re

from .scenario import MAX_UNITS
from .seven_days import SPEAKER, Span, literal
from .seven_days_guarded_lines import EXPRESSION_PATTERN, JAPANESE_LETTERS, available_guard_lines
from .seven_days_independent_branches import CONFIG as BASE, SevenDaysIndependentBranches
from .seven_days_matched_controls import outer_language_branches
from scriptneko.sdk import FormatError, Unit


ID = 'vn_kirikiri:seven-days-en-gameplay-lines'
CONFIG = {'variant': 'seven-days-en-gameplay-lines-v1'}
WAIT = r'\[wait time=(?:[0-9]{1,6}|"[0-9]{1,6}")\]'
IMAGE_TRANSITION = re.compile(r'\[ig st=[^\s"\[\]\\]{1,120} time=[0-9]{1,6}\]')
TEXT = r'(?P<text>[^\[\]\r\n]{1,8192})'
QUOTED = re.compile(r'\[「\]' + TEXT + r'\[」\]\[c\]')
COND = r'\[if exp="[^"\[\]\\\r\n]{1,256}"\]\[eval exp="[^"\[\]\\\r\n]{1,256}"\]\[clearsg\]'
VOICE = r'\[ps n=[^\s\[\]"\x27&%|\\]{1,128} v=(?:"[a-zA-Z0-9_.-]{1,128}"|[a-zA-Z0-9_.-]{1,128})\]'
FALL_EN = re.compile(r'(?P<control>' + COND + VOICE + r')\[「\]' + TEXT + r'\[」\]\[c\]\[endif\]')
FALL_ALT = re.compile(r'(?P<control>' + COND + VOICE + r')' + TEXT + r'\[c\]\[endif\]')
JUMP = re.compile(TEXT + r'(?P<route>\[jump target=\*[^\s"\[\]\\]{1,128}\])')
DAMAGE = re.compile(r'(?P<stat>' + EXPRESSION_PATTERN + r')' + TEXT + r'\[c\]')
VOICE_ID = re.compile(r'\[ps n=(?P<name>[^\s\[\]"\x27&%|\\]{1,128}) v="(?P<voice>[a-zA-Z0-9_.-]{1,128})"\]')


def span(line, original, match, speaker=None):
    text = match['text'].strip(' \t')
    value = match['text']
    if not literal(text):
        return None
    indent = len(original) - len(original.lstrip(' \t'))
    start = indent + match.start('text') + len(value) - len(value.lstrip(' \t'))
    return line,start,start+len(text),text,speaker


def short_gameplay(lines, opener):
    branches = outer_language_branches(lines,opener)
    if not branches or any(len(branch)!=1 for branch in branches):
        return None
    english, alternate = (lines[branch.start].strip() for branch in branches)
    line = branches[0].start
    selected, translated = FALL_EN.fullmatch(english), FALL_ALT.fullmatch(alternate)
    if selected and translated and selected['control']==translated['control'] and JAPANESE_LETTERS.search(translated['text']):
        speaker = SPEAKER.fullmatch(selected['control'][selected['control'].rindex('[ps '):])
        return span(line,lines[line],selected,speaker[1]) if speaker else None
    selected = JUMP.fullmatch(english)
    translated = JUMP.fullmatch(alternate) or JUMP.fullmatch(alternate.removesuffix(']'))
    if selected and translated and selected['route']==translated['route'] and JAPANESE_LETTERS.search(translated['text']):
        return span(line,lines[line],selected)
    selected, translated = DAMAGE.fullmatch(english), DAMAGE.fullmatch(alternate)
    if selected and translated and selected['stat']==translated['stat'] and translated['text']=='！':
        return span(line,lines[line],selected)
    return None


def timed_farewell(lines, opener):
    tokens = [line.strip() for line in lines[opener+1:opener+13]]
    if len(tokens)!=12:
        return None
    wait, source_name, text, next_wait, hide, fade, separator, alternate_hide, alternate_fade, last_wait, voice_only, end = tokens
    source = VOICE_ID.fullmatch(source_name)
    alternate = VOICE_ID.fullmatch(voice_only)
    quoted = QUOTED.fullmatch(text)
    if (not source or not alternate or quoted is None or not IMAGE_TRANSITION.fullmatch(fade)
            or (source['voice'],source['name']+'/')!=(alternate['voice'],alternate['name'])
            or hide!='[hidemsg]' or alternate_hide!=hide or alternate_fade!=fade
            or separator!='[else]' or end!='[endif]'
            or not all(re.fullmatch(WAIT,value) for value in (wait,next_wait,last_wait))):
        return None
    return span(opener+3,lines[opener+3],quoted,source['name'])


class SevenDaysGameplayLines(SevenDaysIndependentBranches):
    format_id = ID

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise FormatError('config','Select the exact Seven Days residual gameplay projection')

    def parse(self,raw,config):
        self.validate_config(config)
        original = SevenDaysIndependentBranches().parse(raw,BASE)
        lines = raw[2:].decode('utf-16-le').splitlines(keepends=True)
        offsets = []
        offset = 0
        for line in lines:
            offsets.append(offset)
            offset += len(line)
        existing = {int(u.key.split('-',2)[1])-1 for u in original.units}
        additions = []
        for opener in available_guard_lines(lines):
            if opener+1 in existing:
                continue
            selected = short_gameplay(lines,opener) or timed_farewell(lines,opener)
            if selected is None:
                continue
            line, start, stop, value, speaker = selected
            if line in existing:
                continue
            key = f'line-{line+1}-gameplay-residual'
            additions.append((Span(key,offsets[line]+start,offsets[line]+stop),Unit(key,value,speaker=speaker)))
        if len(additions)+len(original.units)>MAX_UNITS:
            raise FormatError('limit','Scenario contains too many editable gameplay spans')
        ordered = sorted((*zip(original.state,original.units,strict=True),*additions),key=lambda row:row[0].first)
        return replace(original,format_id=ID,state=tuple(span for span,_ in ordered),
                       units=tuple(replace(unit,order=index) for index,(_,unit) in enumerate(ordered)))
