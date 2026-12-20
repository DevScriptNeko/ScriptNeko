# SPDX-License-Identifier: GPL-3.0-only
"""Project qualified Japanese subtitle literals with exact negated actor operands."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import replace

from scriptneko.sdk import Document

from .dialogue import fail
from .ja_cfsi import CfsiJapaneseArchive
from .negative_ja_sites import SITES
from .rtz import SUBTITLE_WRAPPER, instructions, literal_int
from .rtz_japanese import STRING_OP, U32, VARIANT as NATIVE_VARIANT, ZtdRtzJapaneseLiterals, parse_case
from .rtz_named import split_roster


FORMAT_ID = 'vn_zero_escape_cfsi:ja-negative-literal-actors'
FORMAT_VARIANT = 'ztd-ja-negative-actor-literals-v1'
ARCHIVE_ID = 'vn_zero_escape_cfsi:ja-negative-actors-archive'
ARCHIVE_VARIANT = 'ztd-cfsi-ja-negative-actors-v1'
NATIVE_CONFIG = {'variant':NATIVE_VARIANT}
WRAPPER_BODY = bytes.fromhex('1700541701541702540b005417030d0000000054')
OPERAND_TYPES = (12,84,12,84,11,75,84,14,23)


def branches(code, offsets):
    relative = {0x5e,0x60,0x61,0x62}
    return {start+int.from_bytes(op[1:3],'little',signed=True) for start,op in zip(offsets,code,strict=True) if op[0] in relative} | {
        int.from_bytes(op[1:3],'little') for op in code if op[0]==0x5f}


def collect(funcs, sites):
    by_ref, selected, eligible = defaultdict(list), defaultdict(list), defaultdict(set)
    visited = set()
    for fn, func in enumerate(funcs):
        code = instructions(func.body)
        offsets, at = [], 0
        for op in code:
            offsets.append(at)
            at += len(op)
        targets = None
        for pos, op in enumerate(code):
            if op[0]!=STRING_OP:
                continue
            native_key, = U32.unpack_from(op,1)
            position = func.start + offsets[pos] + 1
            by_ref[native_key].append(position)
            if position not in sites:
                continue
            expected_function, expected_call, subtitle, slot = sites[position]
            stack = code[pos-7:pos+2] if pos>=7 else []
            if (fn!=expected_function or pos+2>=len(code) or offsets[pos+2]!=expected_call
                    or tuple(opcode[0] for opcode in stack)!=OPERAND_TYPES):
                fail('edition','Japanese source actor stack differs from the reviewed layout')
            call = code[pos+2]
            wrapper = int.from_bytes(call[1:3],'little')
            if (call[0]!=0x52 or call[3]!=4 or wrapper>=len(funcs)-1 or funcs[wrapper].tag!=SUBTITLE_WRAPPER
                    or funcs[wrapper].arity!=4):
                fail('edition','Japanese native subtitle call differs')
            body = funcs[wrapper].body
            if not (body.startswith(WRAPPER_BODY) and len(body)==len(WRAPPER_BODY)+5
                    and body[-5]==0x53 and body[-2:]==b'\x06\x63'):
                fail('edition','Japanese native subtitle renderer wrapper differs')
            if (stack[8]!=b'\x17\x00' or literal_int(stack[0])!=subtitle or literal_int(stack[2])!=subtitle
                    or literal_int(stack[4])!=slot):
                fail('edition','Japanese source actor operand differs')
            if targets is None:
                targets = branches(code, offsets)
            if targets.intersection(offsets[pos-6:pos+3]):
                fail('edition','Japanese subtitle stack has an alternate entry')
            selected[native_key].append((position,(subtitle,-slot)))
            eligible[native_key].add(position)
            visited.add(position)
    if visited!=sites.keys():
        fail('edition','Reviewed Japanese source actor operands are missing')
    return by_ref, selected, eligible


class NativeNegativeLiterals(ZtdRtzJapaneseLiterals):
    def __init__(self, sites):
        self.sites = sites

    def witnesses(self, functions):
        return collect(functions,self.sites)

    def parse_native(self, raw):
        result = parse_case(raw,self.witnesses)
        if {offset for _,refs in result[-1] for offset in refs}!=self.sites.keys():
            fail('edition','One or more reviewed Japanese text references are shared or unrecognized')
        return result


class ZtdNegativeJapaneseActorLiterals:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT_ID

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or config.keys()!={'variant','member'} or config['variant']!=FORMAT_VARIANT
                or type(config['member']) is not str or config['member'] not in SITES):
            fail('config','Select an exact Japanese source event for actor projection')

    def parse(self, raw, config):
        self.validate_config(config)
        _, roster, native = split_roster(raw)
        sites = SITES[config['member']]
        doc = NativeNegativeLiterals(sites).parse(native,NATIVE_CONFIG)
        units = []
        for unit, (_,references) in zip(doc.units,doc.state,strict=True):
            choices = {sites[offset][3] for offset in references}
            if len(choices)!=1 or (slot:=next(iter(choices))) not in roster:
                fail('edition','A reviewed Japanese dialogue lacks an unambiguous original actor')
            units.append(replace(unit,speaker=roster[slot]))
        return Document(self.format_id,raw,tuple(units),doc.state)

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail('contract','Expected a captured Japanese subtitle document')
        old = self.parse(document.raw,config)
        if document!=old or document.state!=old.state:
            fail('snapshot','Japanese subtitle or actor metadata differs from its capture')
        prefix, _, raw = split_roster(old.raw)
        native = NativeNegativeLiterals(SITES[config['member']])
        result = prefix+native.render(native.parse(raw,NATIVE_CONFIG),translations,NATIVE_CONFIG)
        fresh = self.parse(result,config)
        if fresh.units!=tuple(replace(u,source=translations.get(u.key,u.source)) for u in old.units):
            fail('verify','Edited Japanese dialogue or original actor differs after reopening')
        return result


class CfsiNegativeJapaneseActorArchive(CfsiJapaneseArchive):
    codec_id = ARCHIVE_ID

    def validate_config(self, config):
        if not isinstance(config,Mapping) or dict(config)!={'variant':ARCHIVE_VARIANT}:
            fail('config','Select the audited Zero Time Dilemma Japanese actor archive')

    def project(self, source):
        entries, base, state, prefixes, index = super().project(source)
        return entries,base,state,prefixes,replace(index,codec_id=self.codec_id)

    def adapter_for(self, member):
        formatter = ZtdNegativeJapaneseActorLiterals()
        cfg = {'variant':FORMAT_VARIANT,'member':member}
        formatter.validate_config(cfg)
        return formatter,cfg
