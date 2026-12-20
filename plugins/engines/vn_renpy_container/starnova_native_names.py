# SPDX-License-Identifier: GPL-3.0-only
"""Source-pinned static actor labels for the local Starnova Steam build."""
import ast
from collections import Counter
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import struct

from .archive import RPA3Python2ArchiveCodec, aliases, length
from .compiled import _frame, _text_name
from .compiled_graph import parse_graph
from .compiled_ui import attrs, scalar, symbol
from .compiled_editable import EditableCompiledRpycLiterals, targets
from .starnova_scene_labels import added_units, rewrite_labels
from .loader_package import capture
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Cancellation, Document, FormatError, GameAssetError, NativePackageContext


PACKAGE_ID = 'vn_renpy_container:starnova-source-name-package'
FORMAT_ID = 'vn_renpy_container:starnova-source-names'
CONFIG = {'variant':'starnova-6.99.14.3.3347-native-names-v1'}
DIALECT = 'rpyc-6.99.14.3.3347-unlocked-literals-v1'
DECLARATION = 'game/init.rpyc'
PIN = 'f0f7232aa4c41d3d2c0a0beadf9a86d22a7f0bc1dad92e6c0d7da35490622859'
SCRIPTS = ('akiroute', 'common', 'julieroute', 'mariyaroute', 'mikaroute', 'natsukiroute', 'nemuroute', 'sasamiroute')
MEMBERS = tuple(f'game/{name}.rpyc' for name in SCRIPTS)
FILES = (DECLARATION, *MEMBERS)
MAX_DECLARATION = 256 * 1024
MAX_SCRIPT = 4 * 1024**2
MAGIC = b'SNSTCH\x01'


def authored_names(raw, cancellation):
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_DECLARATION or sha256(raw).hexdigest() != PIN:
        raise FormatError('speaker_metadata', 'Starnova character declarations differ from the verified local file')
    graph = parse_graph(_frame(raw,DIALECT).payload,cancellation,symbolic_items=True)
    labels = {}
    for index, node in enumerate(graph.nodes):
        if symbol(graph,index) not in (('renpy.ast','Define'),('renpy.ast','Python')):
            continue
        fields = attrs(graph,index)
        code_id = fields['code'][0]
        if symbol(graph,code_id)!=('renpy.ast','PyCode') or graph.nodes[code_id].state is None:
            raise FormatError('speaker_metadata', 'Unsupported Starnova declaration form')
        code = graph.nodes[graph.nodes[code_id].state]
        if code.kind!='tuple' or len(code.children) not in (4,5):
            raise FormatError('speaker_metadata', 'Unsupported Starnova literal extent')
        leaf=scalar(graph,code.children[1]); body=_text_name(graph.nodes[leaf]) if leaf is not None else None
        if not body or 'Character(' not in body:
            continue
        if len(body)>60000:
            raise FormatError('speaker_metadata', 'Starnova character block exceeds syntax bounds')
        try:
            tree = ast.parse(body)
        except SyntaxError as error:
            raise FormatError('speaker_metadata', 'Starnova declaration syntax differs') from error
        varname = _text_name(graph.nodes[fields['varname'][0]]) if 'varname' in fields else None
        for statement in tree.body:
            if isinstance(statement,ast.Expr):
                alias, call = varname, statement.value
            elif isinstance(statement,ast.Assign) and len(statement.targets)==1 and isinstance(statement.targets[0],ast.Name):
                alias, call = statement.targets[0].id, statement.value
            else:
                continue
            if not alias or not alias.isidentifier() or not isinstance(call,ast.Call) or not isinstance(call.func,ast.Name) or call.func.id!='Character':
                continue
            if not call.args or not isinstance(call.args[0],ast.Constant) or type(call.args[0].value) is not str:
                continue
            name=call.args[0].value
            if len(name)>128 or any(ord(c)<32 or c in '[{' for c in name) or any(k.arg in (None,'dynamic','kind') for k in call.keywords):
                raise FormatError('speaker_metadata', 'Starnova character label is not an inert static literal')
            if alias in labels and labels[alias]!=name:
                raise FormatError('speaker_metadata', 'Starnova character label has conflicting authored values')
            labels[alias]=name
    if len(labels)!=104 or sum(bool(v) for v in labels.values())!=103:
        raise FormatError('speaker_metadata', 'Starnova exact static label table differs')
    return labels


def prefix(declaration):
    return MAGIC + struct.pack('<I',len(declaration)) + declaration


def extract(raw):
    head=len(MAGIC)+4
    if type(raw) is not bytes or not head<len(raw)<=head+MAX_DECLARATION+MAX_SCRIPT or not raw.startswith(MAGIC):
        raise FormatError('speaker_metadata','Expected the exact bounded Starnova projection')
    count,=struct.unpack_from('<I',raw,len(MAGIC))
    if not 1<=count<=MAX_DECLARATION or not 1<=len(raw)-head-count<=MAX_SCRIPT:
        raise FormatError('speaker_metadata','Invalid Starnova declaration or script extent')
    return raw[head:head+count],raw[head+count:]



def inline_actor_label(expression):
    if not isinstance(expression,str) or len(expression)>200 or expression[:1] not in ('"',"'"):
        return None
    try:
        leaf=ast.parse(expression,mode='eval').body
    except SyntaxError:
        return None
    if (not isinstance(leaf,ast.Constant) or type(leaf.value) is not str or not leaf.value.strip()
            or len(leaf.value)>128 or any(ord(char)<32 or char in '[{' for char in leaf.value)):
        return None
    return leaf.value


def inline_speakers(compiled,cancellation):
    graph=parse_graph(_frame(compiled,DIALECT).payload,cancellation,symbolic_items=True)
    uses={}
    for index in range(len(graph.nodes)):
        if symbol(graph,index)!=('renpy.ast','Say'):
            continue
        fields=attrs(graph,index)
        if not fields or 'who' not in fields or 'what' not in fields:
            continue
        expression=_text_name(graph.nodes[fields['who'][0]])
        uses.setdefault(fields['what'][0],set()).add(inline_actor_label(expression))
    return {order:next(iter(names)) for order,names in uses.items() if len(names)==1 and None not in names}


class StarnovaNames:
    api_version=1
    version='1.0.0'
    format_id=FORMAT_ID

    def __init__(self,cancellation=None):
        self.cancel=cancellation or Cancellation()
        self.native=EditableCompiledRpycLiterals(self.cancel)

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config) not in (CONFIG,CONFIG | {'scene_display_labels': True},
                CONFIG | {'scene_display_labels': True,'inline_speaker_labels': True}):
            raise FormatError('config','Expected the exact Starnova actor projection')

    def parse_both(self,raw,config):
        self.validate_config(config)
        declaration, compiled=extract(raw)
        names=authored_names(declaration,self.cancel)
        frequencies=Counter(name for name in names.values() if name)
        names={k:f'{v} [{k}]' if frequencies[v]>1 else v for k,v in names.items()}
        native=self.native.parse(compiled,{'variant':DIALECT})
        if any(u.speaker and u.speaker not in names for u in native.units):
            raise FormatError('speaker_metadata','Unexpected Starnova native speaker alias')
        projected=tuple(replace(u,speaker=names.get(u.speaker) or u.speaker) for u in native.units)
        if config.get('inline_speaker_labels'):
            inline=inline_speakers(compiled,self.cancel)
            projected=tuple(replace(unit,speaker=inline[unit.order])
                            if unit.speaker is None and unit.order in inline else unit for unit in projected)
        if config.get('scene_display_labels'):
            projected += added_units(compiled,DIALECT,self.cancel,len(projected))
        return declaration,native,Document(FORMAT_ID,raw,projected,sha256(raw).digest(),native.diagnostics)

    def parse(self,raw,config):
        return self.parse_both(raw,config)[2]

    def render(self,document,translations,config):
        if type(document) is not Document:
            raise FormatError('snapshot','Expected the original projected Starnova document')
        declaration,native,fresh=self.parse_both(document.raw,config)
        if document!=fresh:
            raise FormatError('snapshot','Starnova document differs from its original native projection')
        if not config.get('scene_display_labels'):
            return prefix(declaration)+self.native.render(native,translations,{'variant':DIALECT})
        edits = targets(translations,{unit.key for unit in fresh.units})
        if document != fresh:
            raise FormatError('snapshot','Starnova source changed during capture')
        existing = {key:value for key,value in edits.items() if not key.startswith('starnova-')}
        displays = {key:value for key,value in edits.items() if key.startswith('starnova-')}
        body = self.native.render(native,existing,{'variant':DIALECT})
        return prefix(declaration)+rewrite_labels(body,displays,DIALECT,self.cancel)


class StarnovaPackage:
    api_version=2
    codec_id=PACKAGE_ID
    version='1.0.0'
    can_write=True

    def __init__(self,cancellation=None):
        self.cancel=cancellation or Cancellation()
        self.io=RPA3Python2ArchiveCodec(self.cancel)

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise GameAssetError('config','Expected the exact Starnova script set')

    def inputs(self,sources,config,context):
        self.validate_context(config, context=context)
        streams=capture(sources,len(FILES))
        if set(streams)!=set(FILES) or any(aliases(a,b) for i,a in enumerate(streams.values()) for b in tuple(streams.values())[i+1:]):
            raise GameAssetError('sources','Expected the complete distinct Starnova script set')
        return streams

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext:
            raise GameAssetError('context','Starnova requires an explicit source/target language context')

    def read(self,stream,bound):
        size=length(stream)
        if not 1<=size<=bound:
            raise GameAssetError('limit','A Starnova stream exceeds its native bounds')
        return self.io.read(stream,0,size)

    def snapshot(self,streams):
        declaration=self.read(streams[DECLARATION],MAX_DECLARATION)
        if sha256(declaration).hexdigest()!=PIN:
            raise GameAssetError('source_fingerprint','Starnova character declaration differs')
        bodies={name:self.read(streams[name],MAX_SCRIPT) for name in MEMBERS}
        head=len(prefix(declaration))
        members=tuple(ArchiveMember(name,name,head+len(bodies[name])) for name in MEMBERS)
        state=tuple(sha256(bodies[name]).digest() for name in MEMBERS)
        return ArchiveIndex(PACKAGE_ID,members,state),declaration,bodies

    def inspect(self,sources,config,*,context):
        return self.snapshot(self.inputs(sources,config,context))[0]

    def checked(self,streams,index):
        fresh,declaration,bodies=self.snapshot(streams)
        if (type(index) is not ArchiveIndex or type(index.state) is not tuple or index!=fresh
                or any(index._members_by_key.get(m.key) is not m for m in index.members)):
            raise GameAssetError('snapshot','Starnova script set changed since inspection')
        return fresh,declaration,bodies

    def read_member(self,sources,index,key,output,config,*,context):
        streams=self.inputs(sources,config,context)
        fresh,declaration,bodies=self.checked(streams,index)
        fresh.member(key)
        if length(output) or output.tell() or any(aliases(output,s) for s in streams.values()):
            raise GameAssetError('stream','Starnova script reads require a distinct empty output')
        self.io.write(output,prefix(declaration)); self.io.write(output,bodies[key])
        self.checked(streams,index)

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        streams=self.inputs(sources,config,context)
        fresh,declaration,bodies=self.checked(streams,index)
        changes=capture(replacements,len(MEMBERS)); sinks=capture(outputs,len(FILES))
        if set(changes)-set(MEMBERS) or set(sinks)!=set(FILES):
            raise GameAssetError('sources','Starnova rebuild requires every exact output')
        all_streams=list(streams.values())+list(changes.values())+list(sinks.values())
        if any(aliases(a,b) for i,a in enumerate(all_streams) for b in all_streams[i+1:]) or any(length(s) or s.tell() for s in sinks.values()):
            raise GameAssetError('stream','Starnova outputs require separate empty streams')
        for name,stream in changes.items():
            raw=self.read(stream,MAX_SCRIPT+MAX_DECLARATION+32)
            try:
                actual,edited=extract(raw)
            except FormatError as error:
                raise GameAssetError('speaker_metadata','Invalid Starnova native replacement') from error
            if actual!=declaration:
                raise GameAssetError('speaker_metadata','Starnova character declarations are immutable')
            bodies[name]=edited
        self.checked(streams,index)
        self.io.write(sinks[DECLARATION],declaration)
        for name in MEMBERS:
            self.io.write(sinks[name],bodies[name])
        self.checked(streams,index)
