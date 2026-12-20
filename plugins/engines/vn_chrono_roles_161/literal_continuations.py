# SPDX-License-Identifier: GPL-3.0-only
"""Extend exact Chrono role attribution over three stock literal controls."""

from dataclasses import replace

from plugins.vn_kirikiri.chrono_conditional_speakers import ChronoInterfaceRoles, stable_foreground
from plugins.vn_kirikiri.chrono_jotter import INLINE_CONTROL, SPEAKER_CALL
from plugins.vn_kirikiri.scenario import KagScenario

from .formats import ChronoInterfaceAdditionalRoles


SOUND = '@se storage="s(55).wav"'
FLAG = '@eval exp="f.s1009=1"'
IF_ZERO = '@if exp="(f.s1037==0)"'
IF_ONE = '@if exp="(f.s1037==1)"'


def source_actor(lines, unit):
    if unit.speaker is not None or unit.key.startswith('ui-'):
        return None
    index = int(unit.key.split('-')[1])-1
    if index<2 or '[' in INLINE_CONTROL.sub('',lines[index]).replace('[[',''):
        return None
    previous = lines[index-1].strip()
    before_previous = lines[index-2].strip()
    source = None
    if previous in (SOUND,FLAG,IF_ZERO):
        source = before_previous
        if previous==SOUND and index>=3 and stable_foreground(source):
            source = lines[index-3].strip()
    elif index>=3 and before_previous==FLAG and stable_foreground(previous):
        source = lines[index-3].strip()
    elif index>=6 and previous==IF_ONE:
        first_if, ignored_line, cue, close = (row.strip() for row in lines[index-5:index-1])
        if (first_if==IF_ZERO and ignored_line and not ignored_line.startswith(('*','@','['))
                and cue==SOUND and close=='@endif'):
            source = lines[index-6].strip()
    named = SPEAKER_CALL.fullmatch(source) if source else None
    return named[1] if named else None


def project_roles(document, config):
    text,_,_ = KagScenario._decode(document.raw,config['encoding'])
    lines = text.splitlines()
    return replace(document,units=tuple(replace(unit,speaker=actor) if (actor:=source_actor(lines,unit)) else unit
                                        for unit in document.units))


class ChronoDirectLiteralRoles(ChronoInterfaceRoles):
    format_id = 'vn_chrono_roles_161:literal-continuations'

    def parse(self,raw,config):
        return project_roles(super().parse(raw,config),config)


class ChronoRetainedLiteralRoles(ChronoInterfaceAdditionalRoles):
    format_id = 'vn_chrono_roles_161:retained-literal-continuations'

    def parse(self,raw,config):
        return project_roles(super().parse(raw,config),config)
