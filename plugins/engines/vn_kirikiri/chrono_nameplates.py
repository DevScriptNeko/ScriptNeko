# SPDX-License-Identifier: GPL-3.0-only
"""The eight English NPC captions of the reviewed Chrono Jotter Data.xp3.

macro_name.ks supplies a literal id to npc, which displays it via nametext
or drawNameFrame in main/macro_dia.ks. The macro name remains the actor ID.
No command, conditional, alias, anonymous or player-name slot is editable.
"""
from hashlib import sha256
import re
import unicodedata

from scriptneko.sdk import FormatError

from .chrono_jotter_direct_ui import Span

# Line of opening [macro] (one-based), and the unchanged speaker key.
_ROWS = ((9, 'ibuki'), (16, 'yoruno'), (23, 'inndou'), (30, 'toyama'),
         (37, 'takei'), (44, 'asakura'), (51, 'koitsumi'), (72, 'sakura'))
_LAYOUT = '01748710714bac5aaa931553126ec98c1f8a6fdf6d54533e23ac26f2ecf9aedd'
_LITERAL = re.compile(r'\[npc \* id="([^"\r\n]{1,64})"\](?:\r?\n)?')
# main/function.ks history_color compares captions with the stock name
# table. Keep its non-caption lookup keys out of replacement strings.
_HISTORY = frozenset((
    '0992ebb7bd6ba843', '103aaaebdbf1c885', '1f2a594d85b80385', '264c8c381bf16c98',
    '325487912ffa28ec', 'a03b221c6c6eae71', '7c444e792a31b81e', '844b8cc8dff7c1d8',
    'b1355e71372678af', 'c558766d49de5886', 'cdad9854dd951f77', 'd9ad3dfcee00bea1',
    'da34836088811735', 'f85689d703d013b2', 'ffe5afc5549f5ee3',
))


def _identity(value):
    norm = unicodedata.normalize('NFKC', value).casefold()
    if (value != value.strip() or '  ' in value or not value[0].isalpha()
            or any(unicodedata.category(c)[0] not in 'LM' and c not in " '-’·,，" for c in value)
            or norm in ('主角', 'female student')
            or sha256(norm.encode()).hexdigest()[:16] in _HISTORY):
        raise FormatError('text', 'Expected a distinct literal character name without controls')
    return norm


def fields(text):
    if len(text) > 16384:
        raise FormatError('limit', 'Unexpected speaker caption file size')
    lines = text.splitlines(keepends=True)
    masked, seen, fields = list(lines), set(), []
    for row, macro in _ROWS:
        if (row + 1 >= len(lines) or lines[row - 1].strip() != '[macro name=' + macro + ']'
                or lines[row + 1].strip() != '[endmacro]' or not (slot := _LITERAL.fullmatch(lines[row]))):
            raise FormatError('syntax', 'Unexpected NPC caption block')
        identity = _identity(slot[1])
        if identity in seen:
            raise FormatError('text', 'Distinct speaker macros need distinct captions')
        seen.add(identity)
        start = sum(map(len, lines[:row])) + slot.start(1)
        fields.append(('ui-npc-' + macro, Span(start, start + len(slot[1]), slot[1], '"', 'kag')))
        masked[row] = lines[row][:slot.start(1)] + '\0' + lines[row][slot.end(1):]
    if sha256(''.join(masked).encode()).hexdigest() != _LAYOUT:
        raise FormatError('structure', 'Only literal NPC caption fields may change')
    return tuple(fields)
