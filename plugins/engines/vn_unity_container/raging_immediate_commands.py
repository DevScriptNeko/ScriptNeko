# SPDX-License-Identifier: GPL-3.0-only
"""Recover exact, linearly dispatched voice-mixer and autosave frames."""

from dataclasses import replace
import re

from scriptneko.sdk import Document, FormatError

from .raging_projected_base import NAME, PADDING, START, VOICE_BEFORE_START, Span, decode, literal
from .raging_parenthesized_names import RagingLoopParenthesizedCastMessages, cast_messages


IMMEDIATE_CONFIG = {'variant':'raging-loop-unity-2018-windows-textasset-immediate-commands-v1'}
STOCK_COMMANDS = frozenset(('#Save()','#SoundEffect(Voice,-1)'))
INLINE = re.compile(r'(?P<lead>[^#]+?) +(?P<marker>#[0-9]{1,4})(?P<tail>(?:[^0-9].*)?)')


def immediate_commands(text):
    """Identify one transparent stock command in a complete named native frame."""
    active = False
    name, voice = False, False
    command = None
    literals = 0
    qualified = {}
    for number,raw in enumerate(text.split('\n'),1):
        line = raw.removesuffix('\r')
        if START.fullmatch(line):
            active, command, literals = name, None, 0
        elif line == '#MesEnd()':
            if active and command and literals:
                qualified[command[0]] = command[1]
            active = False
        elif active:
            value = line.strip(PADDING)
            if value.startswith('#'):
                if command is None and line in STOCK_COMMANDS:
                    command = (number,line)
                else:
                    active = False
            elif value:
                literals += 1
        if NAME.fullmatch(line):
            name, voice = True, False
        elif name and not voice and VOICE_BEFORE_START.fullmatch(line):
            voice = True
        else:
            name, voice = False, False
    return qualified


def immediate_messages(text):
    commands = immediate_commands(text)
    lines = text.split('\n')
    hashes = {}
    for index,line in enumerate(lines):
        content = line.removesuffix('\r')
        match = INLINE.fullmatch(content.strip(PADDING))
        if not match or not literal(match['lead']) or (match['tail'] and not literal(match['tail'])):
            continue
        hashes[index+1] = match
        lines[index] = line.replace('#','＃',1)
    for number,command in commands.items():
        # The virtual space row has the original character offsets, and is never written.
        line = lines[number-1]
        lines[number-1] = ' '*len(command) + ('\r' if line.endswith('\r') else '')
    units,state = cast_messages('\n'.join(lines))
    if not hashes:
        return units,state
    edited, spans = [], []
    for unit,span in zip(units,state.spans,strict=True):
        match = hashes.get(span.line)
        if match is None:
            edited.append(replace(unit,order=len(edited)))
            spans.append(span)
            continue
        if unit.source != match[0].replace('#','＃',1):
            return cast_messages(text)
        for part in ('lead','tail'):
            start,stop = match.span(part)
            value = match[part].strip(PADDING)
            if not value:
                continue
            start += len(match[part]) - len(match[part].lstrip(PADDING))
            edited.append(replace(unit,key=unit.key+'-number-'+part,source=value,order=len(edited)))
            spans.append(Span(span.line,span.start+start,span.start+start+len(value)))
    return tuple(edited),replace(state,spans=tuple(spans))


class RagingLoopImmediateCommandMessages(RagingLoopParenthesizedCastMessages):
    format_id = 'vn_unity_container:raging-loop-immediate-command-frames'
    native_configuration = IMMEDIATE_CONFIG

    def parse(self, raw, config):
        self.validate_config(config)
        _,_,_,text = decode(raw)
        units,state = immediate_messages(text)
        return Document(self.format_id,raw,units,state)

    def render(self, document, translations, config):
        output = super().render(document, translations, config)
        if decode(output)[3].count('@n') != decode(document.raw)[3].count('@n'):
            raise FormatError('literal', 'Targets cannot change the native renderer line marker')
        return output
