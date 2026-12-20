# SPDX-License-Identifier: GPL-3.0-only
"""Edition-scoped projection for three stock English Ren'Py templates."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import struct
import zlib

from .compiled import CompiledRpycLiterals, MAX_BYTES, MAX_LITERAL, _frame
from .compiled_graph import parse_graph
from .projection_graph import attrs, symbol
from scriptneko.sdk import Cancellation, Document, FormatError

ID = 'vn_sound_drop_native:common-templates'
CONFIG = {'variant':'sound-of-drop-en-common-stock-template-controls-v1'}
NATIVE = {'variant':'rpyc-7.1.1.929-unlocked-english-percent-v2'}
INACTIVE_PIN = '578b6ad3324ac0a988e8a052ab01a830e3cafa2c12f4705669f8a787db5ba7cd'
TRAILER = bytes.fromhex('1ff19f93c194bc65c4ee45f2f9c36dcf')
POSITIONAL = '{sn_guard_argument}'
PERCENT = '{sn_guard_percent}'
RATE = '[cache_pct:.1f]'

# Native lookup keys are standard strings from Ren'Py's MIT-licensed engine.
# Each (statement, old, new) row has a distinct immutable lookup key.
ROWS = {
    768: (760, 763, 'Page {}', 1),
    2392: (2384, 2387, 'Image cache: [cache_pct:.1f]% ([cache_size_mb:.1f] MB)', 0),
    2728: (2720, 2723, 'While unpacking {}, unknown type {}.', 2),
}


def fail(code, message):
    raise FormatError(code,message)


def mask(value, node):
    if type(value) is not str or len(value)>MAX_LITERAL or POSITIONAL in value or PERCENT in value:
        fail('control','Expected ordinary text with the exact native placeholders')
    count = ROWS[node][3]
    if count:
        prose = value.replace('{}','')
        if value.count('{}')!=count or '{' in prose or '}' in prose:
            fail('control','Preserve the original positional format placeholders')
        return value.replace('{}',POSITIONAL)
    if value.count('%')!=1 or value.count(RATE+'%')!=1:
        fail('control','Keep the literal percentage sign attached to the cache-rate placeholder')
    return value.replace(RATE+'%',RATE+PERCENT)


def unmask(value, node):
    return value.replace(POSITIONAL,'{}') if ROWS[node][3] else value.replace(PERCENT,'%')


def rewrite(frame, spans, values):
    pieces, at = [], 0
    for span in sorted(spans,key=lambda entry:entry.start):
        if span.node not in values:
            continue
        try:
            encoded = values[span.node].encode('utf-8','strict')
        except UnicodeError:
            fail('text','Expected valid Unicode in a native template')
        if len(encoded)>MAX_LITERAL or frame.payload[span.start:span.start+1]!=b'X' or span.start<at:
            fail('snapshot','Expected ordered native Unicode literal fields')
        pieces.extend((frame.payload[at:span.start],b'X'+struct.pack('<I',len(encoded))+encoded))
        at=span.stop
    pieces.append(frame.payload[at:])
    compressed=zlib.compress(b''.join(pieces),9)
    native = (b'RENPY RPC2'+struct.pack('<III',1,46,len(frame.inactive))
              +struct.pack('<III',2,46+len(frame.inactive),len(compressed))+bytes(12)
              +frame.inactive+compressed+frame.trailer)
    if len(native)>MAX_BYTES:
        fail('limit','Native common text exceeds its archive boundary')
    return native


class SoundDropCommonTemplates:
    api_version=1
    format_id=ID
    version='1.0.0'

    def __init__(self,cancellation=None):
        self.cancellation=cancellation if cancellation is not None else Cancellation()
        self.parent=CompiledRpycLiterals(self.cancellation)

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            fail('config','Select the exact Sound of Drop common template projection')

    def _project(self,raw,config):
        self.validate_config(config)
        original=self.parent.parse(raw,NATIVE)
        frame=_frame(raw,NATIVE['variant'])
        if frame.slot!=2 or sha256(frame.inactive).hexdigest()!=INACTIVE_PIN or frame.trailer!=TRAILER:
            fail('source_fingerprint','Sound of Drop English common script identity changed')
        graph=parse_graph(frame.payload,self.cancellation,symbolic_items=True)
        baseline={span.node:unit for unit,span in zip(original.units,original.state.spans,strict=True)}
        replacements={}
        for node,(statement,old,key,_) in ROWS.items():
            if node>=len(graph.nodes) or node not in baseline:
                fail('source_fingerprint','Native translation lookup position changed')
            row=attrs(graph,statement)
            if (row is None or not {'old','new','language'}<=row.keys()
                    or symbol(graph,statement)!=('renpy.ast','TranslateString') or row['old'][0]!=old
                    or graph.nodes[old].value!=key or row['new'][0]!=node
                    or graph.nodes[row['language'][0]].value!='english'):
                fail('source_fingerprint','Native translation lookup key or branch changed')
            replacements[node]=mask(baseline[node].source,node)
        masked=self.parent.parse(rewrite(frame,original.state.spans,replacements),NATIVE)
        editable=tuple((unit,span) for unit,span in zip(masked.units,masked.state.spans,strict=True) if span.editable)
        if not ROWS.keys()<={span.node for _,span in editable}:
            fail('source_fingerprint','A native template has an unqualified shared use')
        units=tuple(replace(unit,source=baseline[span.node].source) if span.node in ROWS else unit
                    for unit,span in editable)
        doc=Document(ID,raw,units,None,masked.diagnostics)
        return doc,masked

    def parse(self,raw,config):
        return self._project(raw,config)[0]

    def render(self,document,translations,config):
        if type(document) is not Document or not isinstance(translations,Mapping):
            fail('snapshot','Expected the original Sound of Drop common document')
        checked,masked=self._project(document.raw,config)
        keys={unit.key:unit for unit in checked.units}
        if checked!=document:
            fail('snapshot','Sound of Drop common snapshot changed')
        if any(type(key) is not str or key not in keys for key in translations):
            fail('unknown_key','Expected a visible Sound of Drop common key')
        scoped={span.key:span.node for span in masked.state.spans if span.node in ROWS}
        edits={key:mask(value,scoped[key]) if key in scoped else value
               for key,value in translations.items() if value!=keys[key].source}
        if not edits:
            return checked.raw
        native=self.parent.render(masked,edits,NATIVE)
        updated=self.parent.parse(native,NATIVE)
        restored={span.node:unmask(unit.source,span.node) for unit,span in zip(updated.units,updated.state.spans,strict=True)
                  if span.node in ROWS}
        final=rewrite(_frame(native,NATIVE['variant']),updated.state.spans,restored)
        fresh=self.parse(final,config)
        expected=tuple(replace(unit,source=restored[span.node]) if span.node in ROWS else unit
                       for unit,span in zip(updated.units,updated.state.spans,strict=True) if span.editable)
        if fresh.units!=expected:
            fail('verification','Fresh common script read changed an unselected field')
        return final
