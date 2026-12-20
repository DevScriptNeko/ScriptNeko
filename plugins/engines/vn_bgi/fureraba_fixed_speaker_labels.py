# SPDX-License-Identifier: GPL-3.0-only
"""Project verified Fureraba speaker labels without rewriting their native operands."""

from dataclasses import replace
from hashlib import sha256

from .literal_runs import BgiLiteralRuns, OPAQUE_VARIANT
from .scenario import BgiScenario, _literal, fail
from .strict_line_feed import BgiStrictLineFeedRuns


FIXED_ALIAS = 'c4adedc92721b68568edc07f531733d4a3a0233cc62bcbd4a09b053c455d1fa5'
FIXED_PAIRS = frozenset((
    '03474266cef7aa00b962d4e37e2f79a80e016a59d8bd93ee196fe62f0d595355',
    '08ae64668f3317e86d8f11647364974787572324f5b90bbbeeda01d16f77800a',
))


def fixed_label(original,text):
    if not text or _literal(text):
        return None
    digest = sha256(original).hexdigest()
    if digest==FIXED_ALIAS and original.endswith(b'\xd6@'):
        alias = original[:-2].decode('cp932').strip(' \u3000')
        return alias if alias and _literal(alias) else None
    if digest in FIXED_PAIRS:
        parts = text.strip(' \u3000').split(' & ')
        if len(parts)==2 and all(part and _literal(part) for part in parts):
            return ' & '.join(parts)
    return None


class _FixedSpeakerLabels:
    def parse(self,raw,config):
        document = super().parse(raw,config)
        _,_,instructions,operands,jumps = BgiScenario(self.cancellation).layout(
            document.state.inner.state.script,allow_opaque_strings=config['variant']==OPAQUE_VARIANT)
        labels = {}
        for index,(position,opcode,_) in enumerate(instructions):
            if index<2 or opcode!=0x140:
                continue
            actor,text = instructions[index-2:index]
            if actor[1]!=3 or text[1]!=3 or any(offset in jumps for offset in (actor[0],text[0],position)):
                continue
            original,value = operands[actor[2][0]]
            if label := fixed_label(original,value):
                labels[position] = label
        if not labels:
            fail('structure','No supported native speaker labels were found')
        units = []
        for unit in document.units:
            label = labels.get(int(unit.key.split('-')[1],16))
            units.append(replace(unit,speaker=label) if label and not unit.speaker else unit)
        return replace(document,units=tuple(units))


class FurerabaNativeSpeakerLabels(_FixedSpeakerLabels,BgiLiteralRuns):
    format_id = 'vn_bgi:scenario1-fureraba-fixed-speaker-labels'


class FurerabaLineFeedSpeakerLabels(_FixedSpeakerLabels,BgiStrictLineFeedRuns):
    format_id = 'vn_bgi:scenario1-fureraba-line-feed-speaker-labels'
