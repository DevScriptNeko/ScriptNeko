# SPDX-License-Identifier: GPL-3.0-only
"""Project three exact text-literal sayer operands without changing speaker bytes."""

import ast
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import json

from plugins.vn_renpy_container.compiled import CANDIDATE_RPC2_VARIANT, _frame
from plugins.vn_renpy_container.compiled_graph import parse_graph
from plugins.vn_renpy_container.compiled_ui import attrs,symbol
from scriptneko.sdk import Document,FormatError


FORMAT = 'vn_fault_one_percent:english-quoted-speakers'
REN_PY_PARENT = 'vn_renpy_container:rpyc-character-names'
PERCENT_PARENT = 'vn_fault_one_percent:en-literal-percent'
FIRST = ('b5903c2e1a40e92376ca9b95a07142adab2a24d0ffe51e6c9d9723439778e74f',
         '23734fbf7e340846c65b6ec54ac9316450008e2132b31bb14ed8c0f678fd5d78')
SECOND = ('be7513e231c49c3fdde2af2695f3216b710212fd27a451234e278e572aa88844',
          '919112f443600532a5a23083be7872d266d29a1335ced1e22d778e18ffd05303')
SOURCES = {
    'chapter2':('6a49a136e21da1dd842209da50c2ed33c3fdd5fda244b29245bf51035b246d9d',
                '5025c2f92a9695489c46bdb039270aed',
                '4f129e15fe6d3c961fe644d74ea5f2597bde3a57634c9047c3b208c1e1376dfa',
                PERCENT_PARENT,((4460,4468,4463,FIRST),(14381,14390,14384,SECOND))),
    'chapter8':('07733c579efceee394d50c6d2d076cb85cd5f6e629f65b7bb99be54b1ee2e5a3',
                '12ea52bbc9a02721e80b0fbf59e78961',
                'e6de3afb1e54f8cecd10b5937d30de2ad4a8754d502bb0d95dd893b337a0d249',
                REN_PY_PARENT,((2107,2115,2110,FIRST),)),
}


def digest(raw):
    return sha256(raw).hexdigest()


def require(ok,code,message):
    if not ok:
        raise FormatError(code,message)


def capture(config):
    require(isinstance(config,Mapping) and set(config)=={'chapter','parent'}
            and type(config['chapter']) is str and config['chapter'] in SOURCES and isinstance(config['parent'],Mapping),
            'config','Select an exact English Fault One quoted speaker source')
    inherited = dict(config['parent'])
    expected = SOURCES[config['chapter']]
    try:
        encoded = json.dumps(inherited,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
    except (ValueError,TypeError,UnicodeError,RecursionError) as error:
        raise FormatError('config','Expected the pinned Fault One dialogue configuration') from error
    require(digest(encoded)==expected[2],'config','Fault One source locale or inherited dialogue configuration differs')
    return inherited,expected


def labels(raw,witness):
    inactive,trailer,_,_,rows = witness
    frame = _frame(raw,CANDIDATE_RPC2_VARIANT)
    require(digest(frame.inactive)==inactive and frame.trailer.hex()==trailer,'source_fingerprint',
            'Original Fault One English immutable script slot differs')
    graph = parse_graph(frame.payload,symbolic_items=True)
    result = {}
    for owner,who,what,(token_pin,label_pin) in rows:
        require(max(owner,who,what)<len(graph.nodes) and symbol(graph,owner)==('renpy.ast','Say'),
                'source_fingerprint','Fault One quoted speaker statement layout differs')
        fields = attrs(graph,owner)
        require(fields is not None and {'who','what','who_fast'}<=fields.keys()
                and (fields['who'][0],fields['what'][0])==(who,what)
                and graph.nodes[fields['who_fast'][0]].value is False,
                'source_fingerprint','Fault One speaker and dialogue owner no longer agree')
        exact = graph.nodes[who]
        require(exact.kind=='unicode' and digest(exact.value.encode())==token_pin,
                'source_fingerprint','Fault One quoted speaker operand differs')
        literal = ast.parse(exact.value,mode='eval').body
        require(type(literal) is ast.Constant and type(literal.value) is str and literal.value.strip()
                and digest(literal.value.encode())==label_pin,'source_fingerprint','Expected a pinned string literal speaker')
        result[f'rpyc-slot-{frame.slot:02d}-literal-{what:06d}'] = literal.value
    return result


class FaultQuotedSpeakers:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    def __init__(self,host,percent):
        self.host = host
        self.percent = percent

    def validate_config(self,config):
        capture(config)

    def parts(self,raw,config):
        inherited,witness = capture(config)
        speakers = labels(raw,witness)
        parent_id = witness[3]
        native = self.percent.parse(raw,inherited) if parent_id==PERCENT_PARENT else self.host.formats.parse(parent_id,raw,inherited)
        by_key = {unit.key:unit for unit in native.units}
        require(native.raw==raw and speakers.keys()<=by_key.keys() and all(not by_key[key].speaker for key in speakers),
                'source_fingerprint','Fault One quoted speaker was already mapped differently in the inherited projection')
        units = tuple(replace(unit,speaker=speakers[unit.key]) if unit.key in speakers else unit for unit in native.units)
        return native,Document(FORMAT,raw,units,None,native.diagnostics),parent_id,inherited

    def parse(self,raw,config):
        return self.parts(raw,config)[1]

    def render(self,document,translations,config):
        require(type(document) is Document and document.format_id==FORMAT and isinstance(translations,Mapping),
                'snapshot','Expected the exact Fault One quoted speaker document')
        native,checked,parent_id,inherited = self.parts(document.raw,config)
        require(checked==document and len(translations)<=len(checked.units),'snapshot','Fault One quoted speaker snapshot changed')
        replacements = dict(translations)
        require(len(replacements)==len(translations) and all(type(key) is type(value) is str for key,value in replacements.items()),
                'mapping','Expected a bounded map of Fault One text edits')
        result = self.percent.render(native,replacements,inherited) if parent_id==PERCENT_PARENT else self.host.formats.render(native,replacements,inherited)
        projected = self.parse(result,config)
        expected = tuple(replace(unit,source=replacements.get(unit.key,unit.source)) for unit in checked.units)
        require(projected.units==expected,'verification','Fault One quoted labels or inherited dialogue differ after writing')
        return result
