# SPDX-License-Identifier: GPL-3.0-only
"""Expose two exact Chrono speaker routes supplied by the installed KAG macros."""
from dataclasses import replace
import re

from .chrono_jotter import ChronoJotterKag, INLINE_CONTROL, SPEAKER_CALL
from .chrono_jotter_direct_ui import ChronoInterface
from .chrono_jotter_extended import CALL, ExtendedChronoJotterKag
from .scenario import KagScenario


MASKED = 'Ran Ikubi？'
STUDENT = 'Female Student'
IBUKI = re.compile(r'@ibuki？ face="Fibuki-[A-Za-z0-9-]+"')
MOBU = '@mobu face="Fmobu"'
FG = frozenset(('@fg pos="right" storage="sedou-1"',
                '@fg left="900" layer="2" locate="1" storage="sedou-1"'))
FOREGROUND_ATTRIBUTE = re.compile(r'\s+([a-z]+)=(?:"([A-Za-z0-9 ._()\-]+)"|([0-9]+))')
FOREGROUND_VALUES = {
    'storage':re.compile(r'[A-Za-z0-9][A-Za-z0-9 ._()\-]*'),
    'pos':re.compile(r'left|right'),
    'layer':re.compile(r'[0-4]'),
    'locate':re.compile(r'1'),
    'left':re.compile(r'-?\d{1,4}'),
    'top':re.compile(r'0'),
    'time':re.compile(r'\d{1,3}'),
}


def stable_foreground(line, *, allow_second=False):
    if not line.startswith('@fg '):
        return False
    fields, position = {},3
    for field in FOREGROUND_ATTRIBUTE.finditer(line,position):
        key,quoted,bare=field.groups()
        if (field.start()!=position or key not in FOREGROUND_VALUES or key in fields
                or bare is not None and key!='locate'
                or not (allow_second and key == 'time' and quoted == '1000')
                and not FOREGROUND_VALUES[key].fullmatch(quoted if quoted is not None else bare)):
            return False
        fields[key]=quoted if quoted is not None else bare
        position=field.end()
    return position==len(line) and 'storage' in fields


# main/macro_play.ks: fg changes the foreground, se plays a sound.
# system/MainWindow.tjs: quake only changes the visual shake timer.
# Accept only literal observed forms. Never cross an action, branch,
# expression, page/scene break, another dialogue line or other command.
_SOUND = re.compile(r'@se storage="[A-Za-z]\([0-9]{2}\)\.wav"')
_SHAKE = '@quake time="300" vmax="50" hmax="50"'


def _across_effect(lines, line):
    if line < 2:
        return None
    last = lines[line - 1].strip()
    if not (_SOUND.fullmatch(last) or last == _SHAKE or stable_foreground(last, allow_second=True)):
        return None
    previous = line - 2
    if previous and stable_foreground(lines[previous].strip(), allow_second=True):
        previous -= 1
    elif last.startswith('@fg '):
        return None
    source = lines[previous].strip()
    if named := SPEAKER_CALL.fullmatch(source):
        return named[1]
    return '？' if CALL.fullmatch(source) else None


def qualified(document, encoding, *, effects=False, chapter=False, flags=False):
    text,_,_=KagScenario._decode(document.raw,encoding)
    lines = text.splitlines()
    extra = None
    if chapter:
        from .chrono_chapters import speaker_line
        extra = speaker_line(text, lines)
    elif flags:
        from .chrono_literal_flags import speaker_line
        extra = speaker_line(lines)
    revised=[]
    for unit in document.units:
        if unit.speaker or unit.key.startswith('ui-'):
            revised.append(unit)
            continue
        line=int(unit.key.split('-')[1])-1
        speaker=None
        if '[' not in INLINE_CONTROL.sub('',lines[line]).replace('[[',''):
            if line == extra:
                speaker = 'ibuki'
            elif line>=1 and IBUKI.fullmatch(lines[line-1].strip()):
                speaker=MASKED
            elif line>=2 and lines[line-2].strip()==MOBU and lines[line-1].strip() in FG:
                speaker=STUDENT
            elif line>=2 and stable_foreground(lines[line-1].strip()):
                preceding=lines[line-2].strip()
                if named:=SPEAKER_CALL.fullmatch(preceding):
                    speaker=named[1]
                elif CALL.fullmatch(preceding):
                    speaker='？'
            if effects and not speaker:
                speaker = _across_effect(lines, line)
        revised.append(replace(unit,speaker=speaker) if speaker else unit)
    return replace(document,units=tuple(revised))


class ChronoInterfaceRoles(ChronoInterface):
    format_id='vn_kirikiri:chrono-jotter-direct-ui-role-extras'

    def parse(self,raw,config):
        return qualified(super().parse(raw,config),config['encoding'],effects=config['mode'] in ('script-effects','script-flags','chapter'),
                         chapter=config['mode']=='chapter', flags=config['mode']=='script-flags')


class ChronoExtendedRoles(ExtendedChronoJotterKag):
    format_id='vn_kirikiri:chrono-jotter-anonymous-and-exact-roles'

    def parse(self,raw,config):
        return qualified(super().parse(raw,config),config['encoding'])


class ChronoAdjacentRoles(ChronoJotterKag):
    format_id='vn_kirikiri:chrono-jotter-adjacent-and-foreground-roles'

    def parse(self,raw,config):
        return qualified(super().parse(raw,config),config['encoding'])
