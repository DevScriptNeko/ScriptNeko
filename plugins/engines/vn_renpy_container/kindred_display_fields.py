# SPDX-License-Identifier: GPL-3.0-only
"""Two source-pinned Kindred UI literals with unchanged character and application identity."""

from collections.abc import Mapping
from hashlib import sha256
import json
import struct
import zlib

from scriptneko.sdk import Cancellation, Document, FormatError, Unit

from .compiled import ASCII_INT_VARIANTS, MAX_BYTES, MAX_LITERAL, _frame
from .compiled_graph import parse_graph
from .compiled_ui import attrs, scalar, string_positions, ui_controls, ui_spans
from .kindred_actor_names import DECLARATION_PIN, DIALECT
from .kindred_native_speakers import split


ID = 'vn_renpy_container:kindred-exact-display-fields'
CONFIG = 'kindred-7.1.3.1092-display-fields-v1'
PINS = {
    'locked-gallery-caption': (481,('[index]','[count]'),
        'dd429be5b973e8bad7879ca7e68bfa5c339c49517a6a1dfecb807ba4ffaa8e62',
        '14c391cd1dd0fd8faad82b0686f43368c7f6cb09b4971a97509a68918952068c',
        '63607ec430631e2098a87931117c926dc99692c9305de2adf9d969f634a7b8c6'),
    'window-title': (80,(),
        '8b04bd6851000c3ec6afd356c0ec67a64274c09bec2beddce0ec0af9f46709d8',
        '22545b95dab6ec0a3e9d0ea93367392da1d066d57f5695d79dc9c5245bb3d487',
        '7e3701d1cc5703b98abd096bdb1b36b07c39f03ba302c5edec98edd8163e438a'),
}


def digest(raw):
    return sha256(raw).hexdigest()


class KindredDisplayFields:
    api_version = 1
    version = '1.0.0'
    format_id = ID
    can_write = True

    def __init__(self,cancellation=None):
        self.cancellation = cancellation or Cancellation()

    def validate_config(self,config):
        if (not isinstance(config,Mapping) or set(config)!={'variant','field'}
                or config['variant']!=CONFIG or type(config['field']) is not str or config['field'] not in PINS):
            raise FormatError('config','Select one exact Kindred Spirits display field')

    def projection(self,raw,config):
        self.validate_config(config)
        declaration,native = split(raw)
        if digest(declaration)!=DECLARATION_PIN:
            raise FormatError('speaker_metadata','Kindred Spirits source character table changed')
        field = config['field']
        leaf,controls,body_pin,inactive_pin,trailer_pin = PINS[field]
        if field=='locked-gallery-caption':
            frame,spans,_,_ = ui_spans(native,DIALECT,self.cancellation)
            if len(spans)!=1 or spans[0].node!=leaf or spans[0].role!='display':
                raise FormatError('display_field','The exact locked-gallery text is no longer in place')
            span = spans[0]
            start,stop,program = span.start,span.stop,span.program
        else:
            frame = _frame(native,DIALECT)
            graph = parse_graph(frame.payload,self.cancellation,symbolic_items=True,ascii_int=DIALECT in ASCII_INT_VARIANTS)
            fields = attrs(graph,74) if len(graph.nodes)>leaf else None
            if fields is None or 'code' not in fields:
                raise FormatError('display_field','Expected the exact native window title declaration')
            code = graph.nodes[fields['code'][0]]
            state = graph.nodes[code.state] if code.state is not None else None
            if state is None or len(state.children)!=4 or scalar(graph,state.children[1])!=leaf:
                raise FormatError('display_field','Expected the exact native window title expression')
            node = graph.nodes[leaf]
            start,stop,program = node.start,node.stop,node.value
        actual = (digest(frame.payload[:start]+frame.payload[stop:]),digest(frame.inactive),digest(frame.trailer))
        if actual!=(body_pin,inactive_pin,trailer_pin):
            raise FormatError('display_field','Kindred Spirits contains changes outside the projected display field')
        positions = string_positions(program,'display')
        if len(positions)!=1:
            raise FormatError('display_field','Expected one literal in the native display expression')
        begin,end,source = positions[0]
        tokens = ui_controls(source,'display')
        if tokens is None or tokens!=(controls,True):
            raise FormatError('control','Kindred Spirits display tokens differ from the original')
        return (Document(ID,raw,(Unit(field,source),),None),raw[:-len(native)],frame,
                start,stop,program,begin,end)

    def parse(self,raw,config):
        return self.projection(raw,config)[0]

    def render(self,document,translations,config):
        if type(document) is not Document or document.state is not None or not isinstance(translations,Mapping):
            raise FormatError('snapshot','Use an inspected Kindred Spirits display field')
        checked,head,frame,start,stop,program,begin,end = self.projection(document.raw,config)
        if document!=checked:
            raise FormatError('snapshot','Kindred Spirits display field changed before rendering')
        key = config['field']
        if not translations:
            return checked.raw
        if set(translations)!={key} or type(translations[key]) is not str or len(translations[key])>MAX_LITERAL:
            raise FormatError('mapping','Supply only the selected Kindred Spirits display text')
        target = translations[key]
        if target==checked.units[0].source:
            return checked.raw
        if ui_controls(target,'display')!=(PINS[key][1],True):
            raise FormatError('control','Preserve the original display variables in order')
        # The installed engine executes Python 2 display expressions.
        program = program[:begin]+'u'+json.dumps(target,ensure_ascii=True)+program[end:]
        encoded = program.encode('utf-8')
        if len(encoded)>MAX_LITERAL:
            raise FormatError('limit','The native display expression is too large')
        new_payload = frame.payload[:start]+b'X'+struct.pack('<I',len(encoded))+encoded+frame.payload[stop:]
        packed = zlib.compress(new_payload,9)
        native = (b'RENPY RPC2'+struct.pack('<III',1,46,len(frame.inactive))
                  +struct.pack('<III',2,46+len(frame.inactive),len(packed))
                  +bytes(12)+frame.inactive+packed+frame.trailer)
        result = head+native
        if len(result)>MAX_BYTES or self.parse(result,config).units!=(Unit(key,target),):
            raise FormatError('display_field','Native replacement changed the projected display identity')
        return result
