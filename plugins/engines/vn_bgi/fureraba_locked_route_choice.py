# SPDX-License-Identifier: GPL-3.0-only
"""Editable literal runs around one fixed separator in a native route label."""

from hashlib import sha256

from scriptneko.sdk import Document, Unit

from .literal_runs import BgiLiteralRuns, Message, Run, Snapshot, runs
from .fureraba_route_choices import CHOICES, HELD_AMPERSAND_PIN, selection_arguments
from .scenario import BgiScenario, OPAQUE_SUFFIX_VARIANT, _literal, fail


NATIVE = {'variant':OPAQUE_SUFFIX_VARIANT,'envelope':'dsc1'}
STOCK_OFFSET, STOCK_LENGTH = 21885, 29
SELECT, OPERAND = 7040, 6976


class FurerabaLockedRouteChoice(BgiLiteralRuns):
    format_id = 'vn_bgi:scenario1-fureraba-locked-route-choice'

    @staticmethod
    def validate_config(config):
        BgiScenario.validate_config(config)
        if config!=NATIVE:
            fail('config','Select the exact Fureraba route with its retained separator')

    @staticmethod
    def inner_config(config):
        return dict(config)

    def parse(self,raw,config):
        self.validate_config(config)
        leaf = BgiScenario(self.cancellation)
        normal = leaf.parse(raw,config)
        script = normal.state.script
        begin, end = STOCK_OFFSET, STOCK_OFFSET+STOCK_LENGTH
        if (normal.units or normal.state.opaque_messages or script[end:end+1]!=b'\0'
                or sha256(script[begin:end]).hexdigest()!=HELD_AMPERSAND_PIN):
            fail('structure','The exact stock route separator anchor was not found')
        base,_,instructions,operands,jumps = leaf.layout(script,allow_opaque_strings=True)
        units, messages, anchors = [],[],0
        for index,(position,opcode,args) in enumerate(instructions[:-1]):
            if opcode!=3 or operands[args[0]][1]!=CHOICES or instructions[index+1][1]!=0x1c:
                continue
            self.check()
            options = selection_arguments(instructions,index)
            if not options or any(options[0][0]<=target<=instructions[index+1][0] for target in jumps):
                fail('structure','The route-choice labels or variable stack were not recognized')
            for label,(push,_,(relative,)) in enumerate(options):
                stock,text = operands[relative]
                key = f'choice-{position:08x}-{label}'
                if not text or not text.strip(' \u3000') or text.encode('cp932')!=stock:
                    fail('structure','The route choice has no editable native literal')
                if (position,push)==(SELECT,OPERAND):
                    spans = runs(text,stock,position)
                    if (len(spans)!=2 or not all(_literal(part) for _,part in spans)
                            or stock[spans[0][0].stop:spans[1][0].start]!=b' & '):
                        fail('structure','The native route separator or either literal changed')
                    parts = tuple((Run(f'{key}-part-{number}',span.start,span.stop),part)
                                  for number,(span,part) in enumerate(spans))
                    anchors += 1
                else:
                    if not _literal(text):
                        fail('structure','The route choice is not a plain literal')
                    left = len(text)-len(text.lstrip(' \u3000'))
                    right = len(text.rstrip(' \u3000'))
                    parts = ((Run(key,len(text[:left].encode('cp932')),len(text[:right].encode('cp932'))),text[left:right]),)
                messages.append(Message(base+push+4,stock,tuple(span for span,_ in parts)))
                units.extend(Unit(span.key,part,order=len(units)) for span,part in parts)
        if anchors!=1:
            fail('structure','The exact stock route separator call was not found')
        return Document(self.format_id,raw,tuple(units),Snapshot(tuple(sorted(config.items())),normal,tuple(messages),0))
