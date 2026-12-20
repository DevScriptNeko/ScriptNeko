# SPDX-License-Identifier: GPL-3.0-only
"""Qualify the exact Windows Starnova Ren'Py confirmation and self-voicing pairs."""

import ast
from collections.abc import Mapping
from hashlib import sha256
from itertools import combinations
import json
import re
from struct import Struct, pack
import zlib

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Cancellation, Document, FormatError, GameAssetError, NativePackageContext, Unit
from .analogue_engine_confirmations import splice
from .compiled import _controls, _frame
from .compiled_editable import targets
from .compiled_graph import parse_graph
from .compiled_ui import symbol
from .highway_help_self_voicing import self_voicing_owner
from .paired_source import PairedRpycSourceCodec, aliases, mapping, normalized_source_md5


FORMAT = 'vn_renpy_container:starnova-engine-display-messages'
PACKAGE = 'vn_renpy_container:starnova-engine-display-pair'
DIALECT = 'rpyc-6.99.14.3.3347-unlocked-literals-v1'
VARIANT = 'starnova-windows-exact-engine-display-pair-v1'
HEADER = Struct('<8sII')
MAGIC = b'SNSTEUI1'
LIMIT = 128 * 1024
ENVELOPE_LIMIT = HEADER.size + LIMIT * 2
ROOT = 'renpy/common/'
MODES = {'layout':('00layout.rpy',308,((281,283,93),)),
         'self-voicing':('00preferences.rpy',356,((184,186,500),(215,217,502),(239,241,504)))}
PINS = {
    'layout': ('2ace734533b833cbb17e6e0ef30c76205478ed13a3411c34649b2408190c572b',
               '32d3ded6a382b366391e56c44a079dad417f8311c533f31b02a13e5f7afddeb0',
               '0997d3b85b6556deb20aee2dd8abbf1f2ed15e872e84e7797806c751b2ae5c8c'),
    'self-voicing': ('9674e1f376e9a4dbbfaae47dd20fbd51a82134626801ea9eebb1ff8897d7b73f',
                     '3cf73775c508b82ad6b6d0d3c584b593b067e09f0033e9665b35bdf141910140',
                     'e72cc15aab88a1043fa4443aaa00e9c3cd7373263d711950ea7b0eecb7003806'),
}
LAYOUT_KEYS = ('DELETE_SAVE','OVERWRITE_SAVE','LOADING','MAIN_MENU')
MESSAGE_KEYS = ('clipboard','debug','normal')
QUOTED = rb'(u?"(?:[^"\\\r\n]|\\[^\r\n])*")'
LAYOUT = re.compile(rb'(?m)^[ \t]*layout\.(' + b'|'.join(key.encode() for key in LAYOUT_KEYS)
                    + rb')[ \t]*=[ \t]*' + QUOTED + rb'[ \t]*\r?$')
MESSAGE = re.compile(rb'[ \t]*(?:\$[ \t]*)?message[ \t]*=[ \t]*_\(' + QUOTED + rb'\)[ \t]*\r?$')


def need(ok, message, code='layout'):
    if not ok:
        raise FormatError(code,message)


def digest(data):
    return sha256(data).hexdigest()


def literal(raw):
    try:
        decoded = ast.literal_eval(raw.decode('ascii'))
    except (UnicodeError,ValueError,SyntaxError) as error:
        raise FormatError('layout','Expected a single native display literal') from error
    need(type(decoded) is str and 0 < len(decoded) <= 4096,'Display literal exceeds its qualified size')
    return decoded


def layout_fields(raw):
    fields = tuple((match[1].decode('ascii'),*match.span(2),literal(match[2])) for match in LAYOUT.finditer(raw))
    need(tuple(row[0] for row in fields)==LAYOUT_KEYS,'Expected four exact native confirmation roles')
    return fields


def voice_field(raw, key, start=0):
    match = MESSAGE.fullmatch(raw)
    need(match is not None,'Expected the exact translated self-voicing expression')
    first, last = match.span(1)
    return key,start+first,start+last,literal(match[1])


def source_fields(raw, kind):
    if kind=='layout':
        return layout_fields(raw)
    lines = raw.splitlines(keepends=True)
    found = []
    for (_,_,at), key in zip(MODES[kind][2],MESSAGE_KEYS,strict=True):
        need(at <= len(lines),'Missing exact self-voicing source line')
        found.append(voice_field(lines[at-1].removesuffix(b'\n'),key,sum(map(len,lines[:at-1]))))
    return tuple(found)


def wire(payload, replacements):
    output, offset = bytearray(),0
    for node, program in replacements:
        output.extend(payload[offset:node.start])
        output.extend(b'X'+pack('<I',len(program))+program)
        offset=node.stop
    output.extend(payload[offset:])
    return bytes(output)


def scan_dependencies(source, compiled, kind, cancellation):
    need(type(source) is type(compiled) is bytes and 0<len(source)<=LIMIT and 0<len(compiled)<=LIMIT,
         'Expected bounded native message source and compiled files','limit')
    filename, count, owners = MODES[kind]
    fields = source_fields(source,kind)
    frame = _frame(compiled,DIALECT)
    need(frame.slot==2 and frame.trailer==normalized_source_md5(source),'Message source and compiled dependency differ','source_digest')
    graph = parse_graph(frame.payload,cancellation,symbolic_items=True)
    need(len(graph.nodes)==count,'Native message graph nodes differ')
    definitions = []
    mode = b'hide' if kind=='layout' else b'exec'
    for ordinal,(owner_id,leaf_id,line) in enumerate(owners):
        owner = graph.nodes[owner_id]
        need(symbol(graph,owner_id)==('renpy.ast','PyCode') and owner.state is not None,'Exact message PyCode owner is absent')
        state = graph.nodes[owner.state]
        need(state.kind=='tuple' and len(state.children)==4 and state.children[1]==leaf_id
             and graph.incoming[leaf_id]==[(owner.state,1)] and graph.incoming[owner.state]==[(owner_id,-1)],
             'Native message PyCode edges differ')
        location = graph.nodes[state.children[2]]
        need(location.kind=='tuple' and len(location.children)==3 and
             [graph.nodes[key].value for key in location.children[:2]]==[ROOT+filename,line]
             and graph.nodes[state.children[3]].value==mode,'Native message PyCode location differs')
        leaf = graph.nodes[leaf_id]
        need(leaf.kind=='unicode','Native message token must be Unicode')
        program = leaf.value.encode('utf-8')
        need(frame.payload[leaf.start:leaf.stop]==b'X'+pack('<I',len(program))+program,'Native message token layout differs')
        if kind=='layout':
            selected = layout_fields(program)
        else:
            need(self_voicing_owner(graph,owner_id),'Self-voicing message owner differs')
            selected = (voice_field(program,MESSAGE_KEYS[ordinal]),)
        definitions.append((leaf,program,selected))
    need(tuple((key,value) for key,_,_,value in fields)==tuple((key,value) for _,_,slots in definitions
           for key,_,_,value in slots),'Literal values differ between source and compiled display paths')
    return fields,frame,definitions


def fingerprints(fields, frame, definitions, source):
    markers = {key:b'<STARNOVA_LOCAL_MESSAGE>' for key,_,_,_ in fields}
    masked = [(leaf,splice(program,slots,markers)) for leaf,program,slots in definitions]
    return digest(splice(source,fields,markers)),digest(frame.inactive),digest(wire(frame.payload,masked))


def scan(source, compiled, kind, cancellation):
    result = scan_dependencies(source,compiled,kind,cancellation)
    need(fingerprints(*result,source)==PINS[kind],'Non-message source or compiled bytes differ','source_fingerprint')
    return result


def envelope(source, compiled):
    need(0<len(source)<=LIMIT and 0<len(compiled)<=LIMIT,'Native message pair exceeds its size limit','limit')
    return HEADER.pack(MAGIC,len(source),len(compiled))+source+compiled


def unpack(raw):
    need(type(raw) is bytes and HEADER.size<len(raw)<=ENVELOPE_LIMIT,'Invalid native display envelope','limit')
    magic, source, compiled = HEADER.unpack_from(raw)
    need(magic==MAGIC and 0<source<=LIMIT and 0<compiled<=LIMIT and HEADER.size+source+compiled==len(raw),
         'Invalid native display envelope length')
    end = HEADER.size+source
    return raw[HEADER.size:end],raw[end:]


def repack(frame, payload, source):
    active = zlib.compress(payload,9)
    return (b'RENPY RPC2'+pack('<III',1,46,len(frame.inactive))
            +pack('<III',2,46+len(frame.inactive),len(active))+bytes(12)+frame.inactive+active
            +normalized_source_md5(source))


class StarnovaEngineMessages:
    api_version, format_id, version = 1, FORMAT, '1.0.0'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()

    @staticmethod
    def validate_config(config):
        need(isinstance(config,Mapping) and set(config)=={'variant','document'} and config['variant']==VARIANT
             and type(config['document']) is str and config['document'] in MODES,'Select the exact Starnova engine display pair','config')

    def parse(self, raw, config):
        self.validate_config(config)
        try:
            fields,_,_ = scan(*unpack(raw),config['document'],self.cancellation)
        except FormatError:
            raise
        except (IndexError,KeyError,TypeError,ValueError) as error:
            raise FormatError('layout','Invalid exact Starnova native display graph') from error
        return Document(FORMAT,raw,tuple(Unit(key=key,source=value,order=i)
                        for i,(key,_,_,value) in enumerate(fields)),None)

    def render(self, document, translations, config):
        need(type(document) is Document,'The original native display snapshot is required','snapshot')
        original = self.parse(document.raw,config)
        need(document==original,'The original native display snapshot differs','snapshot')
        known = {unit.key:unit.source for unit in original.units}
        changes = targets(translations,set(known))
        values = {}
        for key,value in changes.items():
            old = known[key]
            if old==value:
                continue
            need(0<len(value)<=4096 and _controls(old) is not None and _controls(old)==_controls(value)
                 and old.count('\n')==value.count('\n') and all(char=='\n' or 0x20<=ord(char)<=0xFFFF
                 and not 0xD800<=ord(char)<=0xDFFF for char in value),
                 'Keep the native message placeholders and line breaks','control')
            values[key] = ('u'+json.dumps(value,ensure_ascii=True)).encode('ascii')
        if not values:
            return document.raw
        source, compiled = unpack(document.raw)
        fields, frame, definitions = scan(source,compiled,config['document'],self.cancellation)
        target = splice(source,fields,values)
        updated = wire(frame.payload,[(leaf,splice(program,slots,values)) for leaf,program,slots in definitions])
        raw = envelope(target,repack(frame,updated,target))
        fresh = self.parse(raw,config)
        need({unit.key:unit.source for unit in fresh.units}==known|changes,'Fresh native display readback differs','verification')
        return raw


class StarnovaEnginePair:
    api_version, codec_id, version, can_write = 2, PACKAGE, '1.0.0', True

    def __init__(self, cancellation=None):
        self.transport = PairedRpycSourceCodec(cancellation)
        self.format = StarnovaEngineMessages(self.transport.cancellation)

    def validate_config(self, config):
        self.transport.call_format(self.format.validate_config,config)

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale!='en':
            raise GameAssetError('context','The exact Starnova display pair requires English source')

    def checked(self, inputs, config, context, expected=None):
        self.validate_context(config,context=context)
        filename = ROOT+MODES[config['document']][0]
        paths = (filename,filename+'c')
        streams = mapping(inputs,2)
        if set(streams)!=set(paths) or aliases(*streams.values()):
            raise GameAssetError('sources','Supply each distinct Starnova source and compiled message file')
        raw = tuple(self.transport.read(streams[name],LIMIT) for name in paths)
        data = self.transport.call_format(envelope,*raw)
        document = self.transport.call_format(self.format.parse,data,config)
        slot = config['document']
        member = ArchiveMember(slot,f'starnova-engine-{slot}.renpy-pair',len(data))
        index = ArchiveIndex(PACKAGE,(member,),tuple(digest(part) for part in raw))
        if expected is not None and (type(expected) is not ArchiveIndex or expected!=index or expected.state!=index.state):
            raise GameAssetError('conflict','The exact Starnova display pair snapshot differs')
        self.stable(streams,paths,raw)
        return streams,paths,raw,document,index

    def stable(self, streams, paths, original):
        if tuple(self.transport.read(streams[name],LIMIT) for name in paths)!=original:
            raise GameAssetError('conflict','Native display source changed during verification')

    def check_outputs(self, inputs, outputs):
        if any(aliases(*pair) for pair in combinations((*inputs,*outputs),2)) or any(
                self.transport.size(stream,ENVELOPE_LIMIT)!=0 for stream in outputs):
            raise GameAssetError('stream','Supply independent and empty native display outputs')

    def inspect(self, sources, config, *, context):
        return self.checked(sources,config,context)[4]

    def read_member(self, sources, index, member_key, output, config, *, context):
        streams, paths, raw, document, fresh = self.checked(sources,config,context,index)
        if member_key!=fresh.members[0].key:
            raise GameAssetError('unknown_member','No exact Starnova display member matches')
        self.check_outputs(tuple(streams.values()),(output,))
        self.transport.write(output,document.raw)
        self.stable(streams,paths,raw)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        streams,paths,raw,document,fresh = self.checked(sources,config,context,index)
        changes, outputs = mapping(replacements,1),mapping(outputs,2)
        key = fresh.members[0].key
        if set(outputs)!=set(paths) or set(changes)-{key}:
            raise GameAssetError('sources','Both native message files are required as outputs')
        self.check_outputs((*streams.values(),*changes.values()),tuple(outputs.values()))
        result = raw
        if changes:
            replacement = self.transport.read(changes[key],ENVELOPE_LIMIT)
            target = self.transport.call_format(self.format.parse,replacement,config)
            canonical = self.transport.call_format(self.format.render,document,
                                {unit.key:unit.source for unit in target.units},config)
            if replacement!=canonical or self.transport.read(changes[key],ENVELOPE_LIMIT)!=replacement:
                raise GameAssetError('opaque_change','Use the canonical paired native display output')
            result = unpack(canonical)
        self.stable(streams,paths,raw)
        for path, raw_output in zip(paths,result,strict=True):
            self.transport.write(outputs[path],raw_output)
        self.stable(streams,paths,raw)
