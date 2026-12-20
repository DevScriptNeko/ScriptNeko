# SPDX-License-Identifier: GPL-3.0-only
"""Native Fureraba route labels passed to the verified SelectTalk call shapes."""

from dataclasses import replace
from hashlib import sha256

from scriptneko.sdk import Unit
from .scenario import BgiScenario, OPAQUE_SUFFIX_VARIANT, Span, _literal, fail


CHOICES = 'SelectTalk'
HELD_AMPERSAND_PIN = 'f72aef864dcc56a37b4d6353260d5a30940312b684b0d2162690a3d192b983c2'
VARIABLES = tuple(
    instruction
    for cell in (10,11,12)
    for instruction in ((0,(cell,)),(0x3f,(1,)),(0xe5,()))
)


def selection_arguments(instructions, call):
    """Return only literal labels, leaving variable references and absent slots intact."""
    for count, suffix in ((3,VARIABLES), (2,((0,(0,)),*VARIABLES[:6],(0,(0,))))):
        begin = call-count-len(suffix)
        if begin<0:
            continue
        prefix = instructions[begin:begin+count]
        tail = instructions[begin+count:call]
        if all(row[1]==3 for row in prefix) and tuple(row[1:] for row in tail)==suffix:
            return prefix
    return ()


class FurerabaRouteChoices(BgiScenario):
    format_id = 'vn_bgi:scenario1-fureraba-route-choices'

    @staticmethod
    def validate_config(config):
        BgiScenario.validate_config(config)
        if config!={'variant':OPAQUE_SUFFIX_VARIANT,'envelope':'dsc1'}:
            fail('config', 'Select the original Fureraba route-choice configuration')

    def parse(self, raw, config):
        document = super().parse(raw,config)
        if document.units or document.state.opaque_messages:
            fail('structure','The expected route-choice script has no ordinary message calls')
        base, _, instructions, operands, branch_targets = self.layout(document.state.script,allow_opaque_strings=True)
        units, spans = [], []
        for index,(position,opcode,args) in enumerate(instructions[:-1]):
            if opcode!=3 or operands[args[0]][1]!=CHOICES or instructions[index+1][1]!=0x1c:
                continue
            self.check()
            options = selection_arguments(instructions,index)
            if not options or any(options[0][0]<=target<=instructions[index+1][0] for target in branch_targets):
                fail('structure','The route-choice labels or variable stack were not recognized')
            for label,(push,_,(offset,)) in enumerate(options):
                source_bytes,text = operands[offset]
                if position==7040 and push==6976 and sha256(source_bytes).hexdigest()==HELD_AMPERSAND_PIN:
                    continue
                if not text or not _literal(text) or not text.strip(' \u3000') or text.encode('cp932')!=source_bytes:
                    fail('structure','The expected route-choice label is not a plain native literal')
                left = len(text)-len(text.lstrip(' \u3000'))
                right = len(text.rstrip(' \u3000'))
                key = f'choice-{position:08x}-{label}'
                units.append(Unit(key,text[left:right],order=len(units)))
                spans.append(Span(key,base+push+4,text[:left].encode('cp932'),text[right:].encode('cp932')))
        if not units:
            fail('structure','No native route-choice calls were found in this script')
        return replace(document,units=tuple(units),state=replace(document.state,spans=tuple(spans)))
