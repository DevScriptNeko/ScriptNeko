# SPDX-License-Identifier: GPL-3.0-only
"""Retain the complete native MesName label when it contains one literal pair."""

from dataclasses import replace
import re

from scriptneko.sdk import Document

from .raging_projected_base import NAME, PADDING, decode, literal, messages, speaker_label
from .raging_round_lines import RagingLoopRoundRubyMessages, round_line


CAST_CONFIG = {'variant':'raging-loop-unity-2018-windows-textasset-round-ruby-literal-cast-v1'}
PARENTHESIZED_NAME = re.compile(r'#MesName\(([^(),]{1,128}\([^(),]{1,64}\)[^(),]{0,32})\)')
WIDTH = str.maketrans('()','（）')


def cast_messages(text):
    lines = text.split('\n')
    ordinary = set()
    additions = {}
    for index, line in enumerate(lines):
        source = line.removesuffix('\r')
        matched = NAME.fullmatch(source)
        if matched:
            ordinary.add(speaker_label(matched[1]))
            continue
        matched = PARENTHESIZED_NAME.fullmatch(source)
        if matched and len(matched[1]) <= 128 and matched[1] == matched[1].strip(PADDING) and literal(matched[1]):
            additions[index] = matched[1]
    if not additions:
        return messages(text,round_line)
    labels = {}
    for index, label in additions.items():
        normalized = label.translate(WIDTH)
        if normalized in ordinary or normalized in labels and labels[normalized] != label:
            return messages(text,round_line)
        labels[normalized] = label
        # The shadow uses the same character offsets. Only Document.raw is written.
        lines[index] = '#MesName(' + normalized + ')' + ('\r' if lines[index].endswith('\r') else '')
    units, state = messages('\n'.join(lines),round_line)
    return tuple(replace(unit,speaker=labels[unit.speaker]) if unit.speaker in labels else unit for unit in units),state


class RagingLoopParenthesizedCastMessages(RagingLoopRoundRubyMessages):
    format_id = 'vn_unity_container:raging-loop-round-ruby-parenthesized-cast'
    native_configuration = CAST_CONFIG

    def parse(self, raw, config):
        self.validate_config(config)
        _,_,_,text = decode(raw)
        units,state = cast_messages(text)
        return Document(self.format_id,raw,units,state)
