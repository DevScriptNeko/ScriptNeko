# SPDX-License-Identifier: GPL-3.0-only
"""Include Fureraba's literal two-option native selection labels and prompt."""

from dataclasses import replace

from scriptneko.sdk import Unit
from .literal_runs import BgiLiteralRuns, Message, OPAQUE_VARIANT, Run
from .scenario import BgiScenario, MAX_PROJECTED_CHARACTERS, MAX_UNITS, _literal, fail


STORE = ((9,(2,)),(0x10,()),(0,(4,)),(0x20,()),(0x11,()),(2,(4,)))


def selection_arguments(instructions, call):
    """Validate both array stores before taking the two literals and optional prompt."""
    if call<11:
        return ()
    prior = instructions[call-11:call]
    if (prior[0][1:]!=(2,(4,)) or prior[1][1]!=3 or prior[8][1]!=3
            or tuple(row[1:] for row in prior[2:8])!=STORE or prior[9][1:]!=(9,(2,))):
        return ()
    if prior[10][1]==3:
        return prior[1],prior[8],prior[10]
    if prior[10][1:]==(0,(0,)):
        return prior[1],prior[8]
    return ()


class FurerabaSelectEx(BgiLiteralRuns):
    format_id = 'vn_bgi:scenario1-fureraba-select-ex'

    @staticmethod
    def validate_config(config):
        BgiLiteralRuns.validate_config(config)
        if config!={'variant':OPAQUE_VARIANT,'envelope':'dsc1'}:
            fail('config','Select the original Fureraba two-option configuration')

    def parse(self, raw, config):
        normal = super().parse(raw,config)
        base,_,instructions,operands,jumps = BgiScenario(self.cancellation).layout(
            normal.state.inner.state.script,allow_opaque_strings=True)
        units, messages = list(normal.units), list(normal.state.messages)
        for index,(position,opcode,args) in enumerate(instructions[:-1]):
            if opcode!=3 or operands[args[0]][1]!='_SelectEx' or instructions[index+1][1]!=0x1c:
                continue
            self.check()
            options = selection_arguments(instructions,index)
            if not options or any(instructions[index-11][0]<=target<=instructions[index+1][0] for target in jumps):
                fail('structure','The expected Fureraba two-option selection arguments were not found')
            for label,(push,_,(offset,)) in enumerate(options):
                original,text = operands[offset]
                if not text or not _literal(text) or not text.strip(' \u3000') or text.encode('cp932')!=original:
                    fail('structure','The expected Fureraba selection argument is not a plain native literal')
                left = len(text)-len(text.lstrip(' \u3000'))
                right = len(text.rstrip(' \u3000'))
                start = len(text[:left].encode('cp932'))
                stop = len(text[:right].encode('cp932'))
                key = f'select-ex-{position:08x}-{label}'
                units.append(Unit(key,text[left:right],order=len(units)))
                messages.append(Message(base+push+4,original,(Run(key,start,stop),)))
        if len(units)==len(normal.units):
            fail('structure','No supported Fureraba two-option selections were found')
        if len(units)>MAX_UNITS or sum(len(unit.source)+len(unit.speaker or '') for unit in units)>MAX_PROJECTED_CHARACTERS:
            fail('limit','Fureraba two-option selections exceed the document budget')
        return replace(normal,units=tuple(units),state=replace(normal.state,messages=tuple(messages)))
