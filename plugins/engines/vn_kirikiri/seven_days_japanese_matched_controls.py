# SPDX-License-Identifier: GPL-3.0-only
"""Japanese Seven Days text with matched control sequences kept byte-for-byte."""

from collections.abc import Mapping
from dataclasses import replace
from itertools import accumulate

from . import seven_days_display_choice as visual
from .scenario import MAX_BYTES, MAX_UNITS
from .seven_days import SPEAKER, Span, literal
from .seven_days_guarded_lines import available_guard_lines
from .seven_days_guarded_sound import SOUND_SCENE
from .seven_days_japanese_paired_display import SevenDaysJapanesePairedDisplay
from .seven_days_japanese_ruby_choice import (
    CONFIG as CHOICE_CONFIG, SevenDaysJapaneseRubyChoice, SevenDaysJapaneseRubyChoicePackage,
)
from .seven_days_japanese_ruby_context import SevenDaysJapaneseRubyContextExactAnchors
from .seven_days_matched_controls import (
    TERMINAL_CALL, conditional_branch, display_segment, outer_language_branches,
)
from scriptneko.sdk import Document, FormatError, Unit


PAIRED = 'vn_kirikiri:seven-days-ja-matched-display'
RUBY = 'vn_kirikiri:seven-days-ja-matched-ruby-context'
CHOICE = 'vn_kirikiri:seven-days-ja-matched-ruby-choice'
PACKAGE = 'vn_kirikiri:seven-days-ja-matched-ruby-choice-package'
KEY_PART = '-ja-matched-'


def single_literal_pair(lines,left,right,grammar,identity):
    if len(left)!=1 or len(right)!=1:
        return None
    a,b = (grammar.fullmatch(lines[side.start].rstrip('\r\n')) for side in (left,right))
    if a is None or b is None or a[identity]!=b[identity]:
        return None
    a_value,b_value = (display_segment(match['display'],match.start('display')) for match in (a,b))
    return ((right.start,b_value),) if a_value and b_value else None


def mirror(lines,left,right):
    command = single_literal_pair(lines,left,right,TERMINAL_CALL,'command')
    if command:
        return 'call',command
    sound = single_literal_pair(lines,left,right,SOUND_SCENE,'sound')
    if sound:
        return 'sound',sound
    a,b = (conditional_branch(lines,side) for side in (left,right))
    if a and b and a[0]==b[0] and a[1] and b[1]:
        return 'conditional',b[1]
    return None


def additions(native,baseline):
    lines = native[2:].decode('utf-16-le').splitlines(keepends=True)
    offsets = tuple(accumulate(map(len,lines),initial=0))
    claimed = {int(unit.key.split('-',2)[1])-1 for unit in baseline.units}
    for opener in available_guard_lines(lines):
        sides = outer_language_branches(lines,opener)
        if sides is None or claimed.intersection(sides[1]):
            continue
        candidate = mirror(lines,*sides)
        if candidate is None:
            continue
        family, pieces = candidate
        tag = SPEAKER.fullmatch(lines[opener-1].strip()) if opener else None
        for number,(line,(first,end,text)) in enumerate(pieces):
            key = f'line-{line+1}{KEY_PART}{family}-{number}'
            yield Span(key,offsets[line]+first,offsets[line]+end),Unit(key,text,speaker=tag[1] if tag else None)


def extend(native,baseline,format_id):
    projected = (*zip(baseline.state,baseline.units[:len(baseline.state)],strict=True),*additions(native,baseline))
    rows = sorted(projected,key=lambda row:row[0].first)
    if any(left[0].last>right[0].first for left,right in zip(rows,rows[1:])):
        raise FormatError('syntax','Matched source display spans overlap')
    units = tuple(unit for _,unit in rows)+baseline.units[len(baseline.state):]
    if len(units)>MAX_UNITS or len({unit.key for unit in units})!=len(units):
        raise FormatError('limit','Invalid native display unit inventory')
    return replace(baseline,format_id=format_id,state=tuple(span for span,_ in rows),
                   units=tuple(replace(unit,order=index) for index,unit in enumerate(units)))


class JapaneseMatchedDisplay(SevenDaysJapanesePairedDisplay):
    format_id = PAIRED

    def parse(self,raw,config):
        return extend(raw,super().parse(raw,config),self.format_id)


class JapaneseMatchedRuby(SevenDaysJapaneseRubyContextExactAnchors):
    format_id = RUBY

    def parse(self,raw,config):
        return extend(raw,super().parse(raw,config),self.format_id)


class JapaneseMatchedChoice(SevenDaysJapaneseRubyChoice):
    format_id = CHOICE

    def parse(self,raw,config):
        baseline = SevenDaysJapaneseRubyChoice().parse(raw,config)
        return extend(visual.source_bytes(raw),baseline,self.format_id)

    def render(self,document,translations,config):
        if not isinstance(translations,Mapping) or type(document) is not Document:
            raise FormatError('snapshot','Expected a verified Japanese display document')
        if document!=self.parse(document.raw,config):
            raise FormatError('snapshot','Matched text differs from the native scenario')
        expected = {unit.key:unit.source for unit in document.units}
        if any(key not in expected for key in translations):
            raise FormatError('unknown_key','Unknown Japanese display unit')
        matched = {key:value for key,value in translations.items() if KEY_PART in key}
        if any(not literal(value) for value in matched.values()):
            raise FormatError('literal','Replacement must be a plain native display literal')
        base = SevenDaysJapaneseRubyChoice()
        original = base.parse(document.raw,config)
        combined = base.render(original,{key:value for key,value in translations.items() if key not in matched},config)
        if not matched:
            return combined
        adjusted = self.parse(combined,config)
        native = visual.source_bytes(combined)[2:].decode('utf-16-le')
        parts,position = [],0
        for span in adjusted.state:
            if span.key in matched:
                parts.extend((native[position:span.first],matched[span.key]))
                position = span.last
        parts.append(native[position:])
        rewritten = b'\xff\xfe'+''.join(parts).encode('utf-16-le')
        if len(rewritten)>MAX_BYTES:
            raise FormatError('limit','Scenario replacement exceeds aggregate budget')
        result = combined[:visual.PROJECTION_HEADER]+rewritten
        reopened = self.parse(result,config)
        if visual.texts(reopened)!=[(unit.key,translations.get(unit.key,unit.source),unit.speaker,unit.gender)
                                   for unit in document.units]:
            raise FormatError('syntax','Replacement changes source unit identities')
        return result


class JapaneseMatchedChoicePackage(SevenDaysJapaneseRubyChoicePackage):
    codec_id = PACKAGE

    def scenario_format(self):
        return JapaneseMatchedChoice(),CHOICE_CONFIG
