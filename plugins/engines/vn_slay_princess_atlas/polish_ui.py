# SPDX-License-Identifier: GPL-3.0-only
"""Exact Polish localization tables for the Slay screen and gallery lookup keys."""

from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from pickletools import genops
from struct import pack
import zlib

from plugins.vn_renpy_container.compiled import _frame, _metadata
from plugins.vn_renpy_container.compiled_graph import parse_graph
from plugins.vn_renpy_container.compiled_ui import CompiledDisplayText, attrs, exclusive_attrs, our_life_scalar, symbol
from scriptneko.sdk import Cancellation, Document, FormatError

from .polish_lookup_catalog import CATALOG


FORMAT = 'vn_slay_princess_atlas:polish-screen-values'
VARIANT = 'rpyc-8.0.3.22090809-py3-unlocked-literals-v1'
INNER_CONFIG = {'variant':VARIANT,'projection':'ui-only'}
ALIAS_FIELDS = frozenset(f'ui-string-{ordinal:06d}' for ordinal in (24,27,47,55,65,67,69,102))
GET = {'BINGET':2,'LONG_BINGET':5}
PUT = {'BINPUT','LONG_BINPUT'}


def need(ok, text):
    if not ok:
        raise FormatError('variant',text)


def table(config):
    need(isinstance(config,Mapping) and set(config) == {'member'} and config['member'] in ('screens','gallery','gallery-hints'),
         'Select an exact Slay Polish lookup table')
    return CATALOG[config['member']]


def graph_of(raw):
    frame = _frame(raw,VARIANT)
    graph = parse_graph(frame.payload,Cancellation(),symbolic_items=True)
    _metadata(graph)
    return frame,graph


def selected_rows(graph, known):
    ordinal = 0
    for index in range(len(graph.nodes)):
        if symbol(graph,index) != ('renpy.ast','TranslateString'):
            continue
        key = f'ui-string-{ordinal:06d}'
        ordinal += 1
        fields = attrs(graph,index)
        if fields is None or not {'old','new','language'} <= fields.keys():
            continue
        old = graph.nodes[fields['old'][0]]
        language = graph.nodes[fields['language'][0]]
        if (old.kind == language.kind == 'unicode' and language.value == 'polish'
                and sha256(old.value.encode()).hexdigest() in known):
            yield key,index,fields


def alias_instruction(frame,graph,index):
    owned = exclusive_attrs(graph,index)
    need(owned is not None,'The Slay translation record owner is shared')
    parent, fields = owned
    old, old_ref = fields['old']
    new, new_ref = fields['new']
    need(old == new and graph.incoming[old] == [(parent,old_ref),(parent,new_ref)],'Slay lookup memo alias changed')
    leaf = graph.nodes[old]
    new_key = graph.nodes[graph.nodes[parent].children[new_ref-1]]
    need(leaf.kind == new_key.kind == 'unicode' and new_key.value == 'new','Slay lookup memo field key changed')
    ops = tuple((op.name,value,position) for op,value,position in genops(frame.payload))
    positions = {offset:idx for idx,(_,_,offset) in enumerate(ops)}
    need(leaf.stop in positions and new_key.stop in positions,'Slay lookup memo boundaries changed')
    first = positions[leaf.stop]
    need(first+3 <= len(ops),'Slay lookup memo instructions ended early')
    (put,memo,_),(name_ref,name_id,_),(get,value_id,offset) = ops[first:first+3]
    name_put,name_memo,_ = ops[positions[new_key.stop]]
    need(put in PUT and name_put in PUT and name_ref in GET and get in GET and name_id==name_memo
         and value_id==memo and memo!=name_memo and sum(op in GET and arg==memo for op,arg,_ in ops)==1,
         'Slay lookup memo sequence changed')
    raw = leaf.value.encode()
    return offset,offset+GET[get],b'X'+pack('<I',len(raw))+raw


def materialize(raw,known,aliases,allow):
    frame,graph = graph_of(raw)
    rewrites = []
    observed = set()
    for key,index,fields in selected_rows(graph,known):
        observed.add(key)
        if fields['new'][0] == fields['old'][0]:
            need(key in aliases,'Unqualified Slay lookup aliases cannot be edited')
            if allow is None or key in allow:
                rewrites.append(alias_instruction(frame,graph,index))
    need(len(observed)==len(known),'The exact Slay Polish key set changed')
    if not rewrites:
        return raw
    payload = frame.payload
    for start,stop,change in sorted(rewrites,reverse=True):
        payload = payload[:start]+change+payload[stop:]
    active = zlib.compress(payload,9)
    return (b'RENPY RPC2'+pack('<III',1,46,len(frame.inactive))+pack('<III',2,46+len(frame.inactive),len(active))
            +bytes(12)+frame.inactive+active+frame.trailer)


class LookupValues(CompiledDisplayText):
    format_id = FORMAT

    def __init__(self, known):
        super().__init__()
        self.known = known

    def validate_config(self, config):
        need(config==INNER_CONFIG,'Select the exact Slay Polish UI projection')

    def spans(self, raw, variant, **options):
        frame,spans,strings,menus = super().spans(raw,variant,expression_scalar=our_life_scalar,**options)
        _,graph = graph_of(raw)
        wanted = {key for key,_,_ in selected_rows(graph,self.known)}
        admitted = tuple(span for span in spans if span.role=='translation' and span.key in wanted)
        need(len(wanted)==len(self.known) and not menus,'Slay Polish screen native key inventory differs')
        return frame,admitted,strings,menus


def shell_sha(frame,spans):
    remaining = bytearray()
    last = 0
    for span in sorted(spans,key=lambda item:item.start):
        need(last <= span.start < span.stop <= len(frame.payload),'Slay Polish lookup leaf extents overlap')
        remaining.extend(frame.payload[last:span.start])
        remaining.append(0)
        last = span.stop
    remaining.extend(frame.payload[last:])
    state = sha256()
    for part in (frame.inactive,frame.trailer,remaining):
        state.update(len(part).to_bytes(8,'little'))
        state.update(part)
    return state.hexdigest()


class SlayPolishUi:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'
    can_write = True

    def validate_config(self, config):
        table(config)

    def parse(self, raw, config):
        selection = table(config)
        known = frozenset(selection['keys'])
        aliases = ALIAS_FIELDS if config['member']=='screens' else frozenset()
        normalized = materialize(raw,known,aliases,None)
        codec = LookupValues(known)
        frame,spans,*_ = codec.spans(normalized,VARIANT)
        need(len(spans)==len(known) and shell_sha(frame,spans)==selection['shape_sha256'],
             'Slay Polish localization graph differs outside its selected new values')
        document = codec.parse(normalized,INNER_CONFIG)
        return replace(document,raw=raw)

    def render(self, original, translations, config):
        need(type(original) is Document and isinstance(translations,Mapping),'Use the original Slay Polish document')
        stable = self.parse(original.raw,config)
        need(original==stable and len(translations)<=len(stable.units),'Slay Polish UI snapshot is inconsistent')
        previous = {unit.key:unit.source for unit in stable.units}
        changes = dict(translations)
        need(changes.keys() <= previous.keys() and all(type(value) is str for value in changes.values()),
             'Only qualified Slay Polish translations may be edited')
        requested = {key:value for key,value in changes.items() if value!=previous[key]}
        if not requested:
            return original.raw
        selection = table(config)
        known = frozenset(selection['keys'])
        aliases = ALIAS_FIELDS if config['member']=='screens' else frozenset()
        admitted = materialize(original.raw,known,aliases,requested.keys())
        codec = LookupValues(known)
        output = codec.render(codec.parse(admitted,INNER_CONFIG),requested,INNER_CONFIG)
        fresh = self.parse(output,config)
        need(fresh.units==tuple(replace(unit,source=requested.get(unit.key,unit.source)) for unit in stable.units),
             'Unchanged Slay Polish values differ after rebuilding')
        return output

    def validate_native_replacement(self,candidate,canonical,config):
        self.parse(canonical,config)
        need(candidate==canonical,'The native Slay Polish replacement must match the canonical export')
