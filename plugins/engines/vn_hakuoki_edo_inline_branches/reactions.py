# SPDX-License-Identifier: GPL-3.0-only
"""Isolated quoted reactions in the exact English STORY. Preserve both quotes."""
import re
from dataclasses import replace
from plugins.vn_hakuoki_fixed_controls.quote_interiors import EdoQuoteInteriors
from plugins.vn_hakuoki_fixed_controls.native_stcm import INS, fail
from plugins.vn_hakuoki_fixed_controls.edo_numbered_labels import label_class
from plugins.vn_hakuoki_fixed_controls.protagonist_labels import PROTAGONIST, NAME_OPERAND_SHA256
from .text import pin, text_at
from .punctuation_roles import EdoPunctuationRoles
from .reaction_slots import SLOTS

QUOTED = re.compile('”(--)?([.!?]{1,3})”')
ADVANCE = {'.': 24, '!': 26, '?': 36}


class ReactionQuotes(EdoQuoteInteriors):
    admission = {'edo': {
        digest: entries + tuple((offset, 0, pointer) for offset, pointer, _ in SLOTS.get(digest, ()))
        for digest, entries in EdoQuoteInteriors.admission['edo'].items()
    }}
    replacement_error = 'Keep the original quotes and dashes. Use punctuation within the original glyph width.'

    def valid_fragment(self, value):
        return QUOTED.fullmatch(value) is not None or super().valid_fragment(value)

    def valid_replacement(self, source, value):
        initial = QUOTED.fullmatch(source)
        if not initial:
            return super().valid_replacement(source, value)
        after = QUOTED.fullmatch(value)
        return bool(after and after[1] == initial[1]
                    and sum(map(ADVANCE.get, after[2])) <= sum(map(ADVANCE.get, initial[2])))


class EdoReactions(EdoPunctuationRoles):
    format_id = 'vn_hakuoki_edo_inline_branches:quoted-reactions'

    def __init__(self, bound):
        super().__init__(bound)
        self.baseline = ReactionQuotes()

    def projection(self, legacy, branch):
        units = super().projection(legacy, branch)
        original, _ = self.stock(legacy.raw)
        sites = {f'line-{off:07d}-0': setter for off, _, setter in SLOTS.get(pin(original), ())}
        if not sites:
            return units
        output = []
        for unit in units:
            if unit.key in sites:
                setter = sites.pop(unit.key)
                if unit.speaker or not QUOTED.fullmatch(unit.source):
                    fail('snapshot', 'Unexpected reaction in a pinned dialogue')
                if setter is not None:
                    literal = text_at(original, setter + INS.size)
                    if pin(literal.encode()) == NAME_OPERAND_SHA256:
                        name = PROTAGONIST
                    else:
                        label = label_class(literal)
                        if label is None:
                            fail('snapshot', 'Unexpected speaker operand')
                        name = label[1]
                    unit = replace(unit, speaker=name)
            output.append(unit)
        if sites:
            fail('snapshot', 'Missing reaction in a pinned dialogue')
        return tuple(output)

