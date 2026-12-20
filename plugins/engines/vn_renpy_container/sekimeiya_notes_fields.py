# SPDX-License-Identifier: GPL-3.0-only
"""Project exact Sekimeiya note data without executing any Ren'Py or Python code."""
import ast
from dataclasses import dataclass, replace
from hashlib import sha256
import json
from struct import pack
import zlib

from scriptneko.sdk import Cancellation, Document, FormatError, Unit

from .compiled import _controls, _frame, _metadata
from .compiled_editable import targets
from .compiled_graph import parse_graph
from .compiled_ui import symbol


FORMAT = 'vn_renpy_container:sekimeiya-note-titles-and-summaries'
CONFIG = {'variant':'sekimeiya-english-guarded-note-fields-v1'}
DIALECT = 'rpyc-7.4.4.1439-unlocked-literals-v1'
INACTIVE = '897b972460665b6caeda5ee91ba70d8b297c505d1e216d6161b5e038595aee04'
ACTIVE_OTHER = '22491cc7f2dedb743ae49c3edc7138a49f5664e7bac5ddcd641a9afa3574dd74'
TRAILER = bytes.fromhex('d6d8dcc23dbea5f787dd711a99886520')
SOURCE_OTHER = '8c3f064e3a70e27933b74b49c01b709ed588caf14a77a95ff228c945dbd82f24'
TEXT_SHAPE = '7a6b06b7d98c58a37dbafe1fcbf7ea3b72890d3f200bbe6bbb7739610d769495'
MAX_STRING = 32*1024
MAX_CODE = 512*1024


@dataclass(frozen=True)
class Field:
    key: str
    kind: str
    start: int
    end: int
    value: str


@dataclass(frozen=True)
class Snapshot:
    raw_sha256: str
    fields: tuple


def fail(code,message):
    raise FormatError(code,message)


def layout(kind,value):
    if (type(value) is not str or not value.strip() or len(value)>MAX_STRING
            or any(0xD800<=ord(char)<=0xDFFF for char in value)):
        fail('controls','Expected a bounded note title or summary value')
    if kind=='scene':
        if '\n' in value or '\r' in value or (control:=_controls(value)) is None:
            fail('controls','Preserve note title delimiters and tags')
        return control[0]
    if not value.startswith('\n') or not value.endswith('\n') or '\r' in value:
        fail('controls','Notes require their native leading and trailing line breaks')
    result = []
    for line in value[1:-1].split('\n'):
        if (control:=_controls(line)) is None:
            fail('controls','Preserve note summary controls')
        flag = line[:1] if line.startswith(('-','*')) else ''
        tag = None
        if flag=='*':
            fields = line[1:].split('|')
            if len(fields)!=2 or not fields[0].strip() or not fields[1].strip():
                fail('controls','A note picture row requires its exact asset link')
            tag = fields[1]
        result.append((flag,tag,control[0],bool(line.strip())))
    return tuple(result)


def python_fields(program):
    if type(program) is not bytes or len(program)>MAX_CODE or b'\0' in program:
        fail('metadata','Unexpected Sekimeiya note code extent')
    try:
        tree = ast.parse(program.decode('utf-8'),mode='exec')
    except (SyntaxError,UnicodeDecodeError,RecursionError,ValueError) as error:
        raise FormatError('metadata','Malformed original note data block') from error
    if len(tree.body)!=141:
        fail('metadata','The anchored Sekimeiya note records changed')
    line_offsets = [0]
    for index,value in enumerate(program):
        if value==10:
            line_offsets.append(index+1)
    units = []
    seen = set()
    for statement in tree.body:
        call = statement.value if isinstance(statement,ast.Expr) else None
        if (not isinstance(call,ast.Call) or not isinstance(call.func,ast.Attribute)
                or call.func.attr!='add' or not isinstance(call.func.value,ast.Name)
                or call.func.value.id!='notes' or len(call.args)!=1 or call.keywords
                or not isinstance(call.args[0],ast.Dict)):
            fail('metadata','Expected a source note dictionary only')
        node = call.args[0]
        names = [key.value if isinstance(key,ast.Constant) else None for key in node.keys]
        if (len(names)!=len(set(names)) or not {'id','chapter','scene','people','summary'}<=set(names)
                or set(names)-{'id','chapter','scene','people','summary','creator'}):
            fail('metadata','A source note has unknown or duplicate fields')
        values = dict(zip(names,node.values,strict=True))
        name,chapter,people = (values[key] for key in ('id','chapter','people'))
        if (not isinstance(name,ast.Constant) or type(name.value) is not str or not name.value
                or len(name.value)>60 or name.value in seen or not isinstance(chapter,ast.Constant)
                or type(chapter.value) is not int or not isinstance(people,ast.Constant)
                or type(people.value) is not str):
            fail('metadata','Source note identity is outside the authored schema')
        seen.add(name.value)
        for key in ('scene','summary'):
            value = values[key]
            if not isinstance(value,ast.Constant) or type(value.value) is not str:
                fail('metadata','Source note text requires one literal field')
            start = line_offsets[value.lineno-1]+value.col_offset
            end = line_offsets[value.end_lineno-1]+value.end_col_offset
            units.append(Field(f'note-{name.value}-{key}',key,start,end,value.value))
    return tuple(units)


def proof_pins(source,fields):
    cuts, shapes,previous = [], [],0
    for unit in sorted(fields,key=lambda item:item.start):
        if not previous<=unit.start<unit.end<=len(source):
            fail('metadata','Note literal byte offsets overlap')
        immutable = source[previous:unit.start]
        cuts.extend((pack('<I',len(immutable)),immutable))
        previous = unit.end
        shapes.append((unit.key,layout(unit.kind,unit.value)))
    tail = source[previous:]
    cuts.extend((pack('<I',len(tail)),tail))
    return sha256(b''.join(cuts)).hexdigest(),sha256(json.dumps(shapes,ensure_ascii=False).encode()).hexdigest()


def unpack_note(raw,cancellation):
    if type(raw) is not bytes or len(raw)>600*1024:
        fail('limit','Expected a bounded native Sekimeiya notes member')
    frame = _frame(raw,DIALECT)
    if sha256(frame.inactive).hexdigest()!=INACTIVE or frame.trailer!=TRAILER:
        fail('metadata','The Sekimeiya notes member does not have the exact inactive slot and original source digest')
    graph = parse_graph(frame.payload,cancellation,symbolic_items=True,ascii_int=True)
    _metadata(graph)
    if len(graph.nodes)!=68 or symbol(graph,34)!=('renpy.ast','PyCode'):
        fail('metadata','The native note data ancestor changed')
    node = graph.nodes[34]
    if node.state!=41 or graph.nodes[41].children[1]!=36 or graph.incoming[36]!=[(41,1)]:
        fail('metadata','The target note program is not the exact exclusive native field')
    literal = graph.nodes[36]
    if (literal.kind!='unicode' or frame.payload[literal.start:literal.start+1]!=b'X'
            or sha256(frame.payload[:literal.start]+frame.payload[literal.stop:]).hexdigest()!=ACTIVE_OTHER):
        fail('metadata','The rest of the compiled script changed')
    source = literal.value.encode('utf-8')
    fields = python_fields(source)
    return frame,source,fields,literal.start,literal.stop


def replace_values(source,fields,changes):
    for unit in sorted(fields,key=lambda item:item.start,reverse=True):
        target = changes.get(unit.key,unit.value)
        if target==unit.value:
            continue
        if layout(unit.kind,target)!=layout(unit.kind,unit.value):
            fail('controls','Keep note line roles, formatting, and picture links unchanged')
        spelling = ascii(target).encode('ascii')
        physical_breaks = source[unit.start:unit.end].count(b'\n')
        if physical_breaks:
            content = spelling[1:-1]
            if spelling.startswith(b"'"):
                content = content.replace(b'"',b'\\"')
            spelling = b'u"""'+content+b'\\\n'*physical_breaks+b'"""'
        else:
            spelling = b'u'+spelling
        source = source[:unit.start]+spelling+source[unit.end:]
    return source


class SekimeiyaNoteFields:
    api_version,version,format_id = 1,'1.0.0',FORMAT

    def __init__(self,cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()

    def validate_config(self,config):
        if dict(config)!=CONFIG:
            fail('config','Select exact Sekimeiya English authored note fields')

    def parse(self,raw,config):
        self.validate_config(config)
        _,source,fields,_,_ = unpack_note(raw,self.cancellation)
        if proof_pins(source,fields)!=(SOURCE_OTHER,TEXT_SHAPE):
            fail('metadata','Source note commands, id fields or display metadata changed')
        units = tuple(Unit(key=unit.key,source=unit.value,order=order) for order,unit in enumerate(fields))
        return Document(FORMAT,raw,units,Snapshot(sha256(raw).hexdigest(),fields))

    def render(self,document,translations,config):
        if type(document) is not Document or type(document.state) is not Snapshot:
            fail('snapshot','Expected the exact original Sekimeiya notes projection')
        original = self.parse(document.raw,config)
        if original!=document:
            fail('snapshot','Original Sekimeiya note fields or order changed')
        changes = targets(translations,{unit.key for unit in original.units})
        if not any(changes.get(unit.key,unit.source)!=unit.source for unit in original.units):
            return original.raw
        frame,source,fields,start,stop = unpack_note(original.raw,self.cancellation)
        edited = replace_values(source,fields,changes)
        original_literal = frame.payload[start:stop]
        expected = b'X'+pack('<I',len(source))+source
        if expected!=original_literal:
            fail('metadata','The original source string does not occupy the expected native bytes')
        active = zlib.compress(frame.payload[:start]+b'X'+pack('<I',len(edited))+edited+frame.payload[stop:],9)
        output = (b'RENPY RPC2'+pack('<III',1,46,len(frame.inactive))+
                  pack('<III',2,46+len(frame.inactive),len(active))+bytes(12)+frame.inactive+active+frame.trailer)
        fresh = self.parse(output,config)
        if fresh.units!=tuple(replace(unit,source=changes.get(unit.key,unit.source)) for unit in original.units):
            fail('verification','The native note readback differs from the selected literal edits')
        return output

    def validate_native_replacement(self,candidate,canonical,config):
        self.validate_config(config)
        if type(candidate) is not bytes or type(canonical) is not bytes or candidate!=canonical:
            fail('document_integrity','Only the original-based note export is accepted')
