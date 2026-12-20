# SPDX-License-Identifier: GPL-3.0-only
"""Include the two explicit choices in each Fureraba story selection call."""

from dataclasses import replace

from scriptneko.sdk import Unit
from .literal_runs import BgiLiteralRuns, Message, OPAQUE_VARIANT, Run
from .scenario import BgiScenario, MAX_PROJECTED_CHARACTERS, MAX_UNITS, _literal, fail


PARAMETERS = ((0,(0,)),(0,(1,)),(0,(1,)),(0,(0,)))


class FurerabaStoryChoices(BgiLiteralRuns):
    format_id = 'vn_bgi:scenario1-fureraba-story-choices'

    @staticmethod
    def validate_config(config):
        BgiLiteralRuns.validate_config(config)
        if config!={'variant':OPAQUE_VARIANT,'envelope':'dsc1'}:
            fail('config','Select the original Fureraba story-choice configuration')

    def parse(self, raw, config):
        normal = super().parse(raw,config)
        base,_,instructions,operands,jumps = BgiScenario(self.cancellation).layout(
            normal.state.inner.state.script,allow_opaque_strings=True)
        options, messages = [], list(normal.state.messages)
        for index,(position,opcode,args) in enumerate(instructions[:-1]):
            if opcode!=3 or operands[args[0]][1]!='SelectTalk' or instructions[index+1][1]!=0x1c:
                continue
            self.check()
            if index<6:
                fail('structure','The expected Fureraba story choice arguments were not found')
            pushes = instructions[index-6:index-4]
            flags = tuple(row[1:] for row in instructions[index-4:index])
            if (flags!=PARAMETERS or any(row[1]!=3 for row in pushes)
                    or any(pushes[0][0]<=target<=instructions[index+1][0] for target in jumps)):
                fail('structure','The expected Fureraba story choice arguments were not found')
            for label,(push,_,(offset,)) in enumerate(pushes):
                original,text = operands[offset]
                if not text or not _literal(text) or not text.strip(' \u3000') or text.encode('cp932')!=original:
                    fail('structure','The expected Fureraba story choice is not a plain native literal')
                left = len(text)-len(text.lstrip(' \u3000'))
                right = len(text.rstrip(' \u3000'))
                start = len(text[:left].encode('cp932'))
                stop = len(text[:right].encode('cp932'))
                key = f'choice-{position:08x}-{label}'
                options.append(Unit(key,text[left:right],order=len(normal.units)+len(options)))
                messages.append(Message(base+push+4,original,(Run(key,start,stop),)))
        if not options:
            fail('structure','No supported Fureraba story choices were found')
        units = normal.units+tuple(options)
        if len(units)>MAX_UNITS or sum(len(unit.source)+len(unit.speaker or '') for unit in units)>MAX_PROJECTED_CHARACTERS:
            fail('limit','Fureraba story choices exceed the document budget')
        return replace(normal,units=units,state=replace(normal.state,messages=tuple(messages)))
