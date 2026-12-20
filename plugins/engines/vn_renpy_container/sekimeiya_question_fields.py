# SPDX-License-Identifier: GPL-3.0-only
"""Edit exact Sekimeiya c5 question prompts and hints as native string data."""
import ast
from dataclasses import replace
from hashlib import sha256
from struct import pack
import zlib

from scriptneko.sdk import Cancellation, Document, FormatError, Unit

from .compiled import _frame, _metadata
from .compiled_editable import targets
from .compiled_graph import parse_graph
from .compiled_ui import symbol
from .sekimeiya_notes_fields import DIALECT, Field, Snapshot, proof_pins, replace_values
from .sekimeiya_question_scope import ADMISSIONS, SOURCE_OTHER, TEXT_SHAPE


FORMAT = 'vn_renpy_container:sekimeiya-question-prompts-and-hints'
CONFIG = {'variant':'sekimeiya-english-c5-bounded-question-text-v1'}
INACTIVE = 'afadf1a980dd2f5e0ddb5bf2ed852e79b617a63b56dc85ffceeb12b00cd16d1d'
ACTIVE_OTHER = '8d72dd15bd9adadf0bd93ddf37308b9577eb0268bca3510da82df9a24169edf7'
TRAILER = bytes.fromhex('9859b93ff5c48f82515d22fc59609cf8')
LIMIT = 256*1024


def fail(code,message):
    raise FormatError(code,message)


def question_fields(source,admissions):
    if type(source) is not bytes or len(source)>LIMIT or b'\0' in source:
        fail('metadata','Unexpected bounded question Python source length')
    try:
        tree = ast.parse(source.decode('utf-8'),mode='exec')
    except (SyntaxError,UnicodeDecodeError,RecursionError,ValueError) as error:
        raise FormatError('metadata','Malformed native question data block') from error
    if len(tree.body)!=159:
        fail('metadata','Native question source statements changed')
    line_starts = [0]
    for index,value in enumerate(source):
        if value==10:
            line_starts.append(index+1)
    result,matched = [],set()
    for statement in tree.body:
        if not isinstance(statement,ast.Assign) or len(statement.targets)!=1:
            continue
        target, = statement.targets
        call = statement.value
        if (not isinstance(target,ast.Subscript) or not isinstance(target.value,ast.Name)
                or target.value.id!='c5_answers' or not isinstance(target.slice,ast.Constant)
                or type(target.slice.value) is not str):
            continue
        key_hash = sha256(target.slice.value.encode()).hexdigest()
        role = admissions.get(key_hash)
        if role is None:
            continue
        if (key_hash in matched or not isinstance(call,ast.Call) or not isinstance(call.func,ast.Name)
                or call.func.id!='PlayerQuestion' or call.args):
            fail('metadata','The exact authored question binding changed')
        keywords = {item.arg:item.value for item in call.keywords}
        if len(keywords)!=len(call.keywords):
            fail('metadata','Native question arguments are not unique')
        kind,value = keywords.get('type'),keywords.get(role)
        expected = ('map','character') if role=='prompt' else ('text',)
        if (not isinstance(kind,ast.Constant) or kind.value not in expected
                or not isinstance(value,ast.Constant) or type(value.value) is not str):
            fail('metadata','Native question prompt or input hint is not its exact literal argument')
        start = line_starts[value.lineno-1]+value.col_offset
        end = line_starts[value.end_lineno-1]+value.end_col_offset
        result.append(Field(f'question-{key_hash}-{role}','scene',start,end,value.value))
        matched.add(key_hash)
    if matched!=admissions.keys() or len(result)!=24:
        fail('metadata','Verified question prompt and hint identities are missing')
    return tuple(result)


def unpack_questions(raw,cancellation):
    if type(raw) is not bytes or len(raw)>LIMIT:
        fail('limit','Expected a bounded native question RPYC')
    frame = _frame(raw,DIALECT)
    if sha256(frame.inactive).hexdigest()!=INACTIVE or frame.trailer!=TRAILER:
        fail('metadata','The installed question source lineage changed')
    graph = parse_graph(frame.payload,cancellation,symbolic_items=True,ascii_int=True)
    _metadata(graph)
    if len(graph.nodes)!=68 or symbol(graph,34)!=('renpy.ast','PyCode'):
        fail('metadata','Native question data ancestor changed')
    node = graph.nodes[34]
    if node.state!=41 or graph.nodes[41].children[1]!=36 or graph.incoming[36]!=[(41,1)]:
        fail('metadata','The editable question source field is not the exact exclusive program node')
    literal = graph.nodes[36]
    if (literal.kind!='unicode' or frame.payload[literal.start:literal.start+1]!=b'X'
            or sha256(frame.payload[:literal.start]+frame.payload[literal.stop:]).hexdigest()!=ACTIVE_OTHER):
        fail('metadata','Unrelated native question code changed')
    return frame,literal.value.encode('utf-8'),literal.start,literal.stop


class SekimeiyaQuestionFields:
    api_version,version,format_id = 1,'1.0.0',FORMAT

    def __init__(self,cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()

    def validate_config(self,config):
        if dict(config)!=CONFIG:
            fail('config','Select exact Sekimeiya c5 English prompts and typed-input hints')

    def parse(self,raw,config):
        self.validate_config(config)
        _,source,_,_ = unpack_questions(raw,self.cancellation)
        fields = question_fields(source,ADMISSIONS)
        if proof_pins(source,fields)!=(SOURCE_OTHER,TEXT_SHAPE):
            fail('metadata','Question answers, choice values, frame bindings or display controls changed')
        units = tuple(Unit(key=field.key,source=field.value,order=order) for order,field in enumerate(fields))
        return Document(FORMAT,raw,units,Snapshot(sha256(raw).hexdigest(),fields))

    def render(self,document,translations,config):
        if type(document) is not Document or type(document.state) is not Snapshot:
            fail('snapshot','Expected the exact original Sekimeiya question projection')
        baseline = self.parse(document.raw,config)
        if document!=baseline:
            fail('snapshot','Native question projection was modified')
        edits = targets(translations,{unit.key for unit in baseline.units})
        if not any(edits.get(unit.key,unit.source)!=unit.source for unit in baseline.units):
            return baseline.raw
        frame,source,start,stop = unpack_questions(baseline.raw,self.cancellation)
        native = replace_values(source,baseline.state.fields,edits)
        if frame.payload[start:stop]!=b'X'+pack('<I',len(source))+source:
            fail('metadata','Unexpected native question program source representation')
        payload = frame.payload[:start]+b'X'+pack('<I',len(native))+native+frame.payload[stop:]
        active = zlib.compress(payload,9)
        result = (b'RENPY RPC2'+pack('<III',1,46,len(frame.inactive))+
                  pack('<III',2,46+len(frame.inactive),len(active))+bytes(12)+frame.inactive+active+frame.trailer)
        fresh = self.parse(result,config)
        if fresh.units!=tuple(replace(unit,source=edits.get(unit.key,unit.source)) for unit in baseline.units):
            fail('verification','Edited question literal reopened with different values')
        return result

    def validate_native_replacement(self,candidate,canonical,config):
        self.validate_config(config)
        if type(candidate) is not bytes or type(canonical) is not bytes or candidate!=canonical:
            fail('document_integrity','Only the canonical original-based native question edit is accepted')
