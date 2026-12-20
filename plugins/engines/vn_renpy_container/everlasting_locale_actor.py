# SPDX-License-Identifier: GPL-3.0-only
"""Staged exact locale-aware actor workspace model for Everlasting Summer."""
import ast
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import struct

from .fatal_twelve_actor_names import distinguish
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Cancellation, Document, FormatError, GameAssetError, NativePackageContext
from .archive import aliases,length,RPA3Python2ArchiveCodec
from .loader_package import capture

from .compiled_editable import EditableCompiledRpycLiterals
from .compiled import _frame, _text_name
from .compiled_graph import parse_graph
from .compiled_ui import attrs, scalar, symbol
from .everlasting_ui import TABLE_LIMIT, actor_header, check_table, split_actor_document
from .everlasting_extra_locale_pins import EXTRA


FORMAT='vn_renpy_container:everlasting-locale-actor'
PACKAGE='vn_renpy_container:everlasting-local-actor-files'
MEDIA_PATH='game/media.rpyc'
LOCALE_PATH={'ru':'game/tl/None/translation.rpyc','en':'game/tl/english/translation.rpyc'}
LOCALE_PATH.update({locale:f"game/tl/{row['folder']}/translation.rpyc" for locale,row in EXTRA.items()})
MAGIC=b'SNELAC\x01'
MEDIA='3b24e866698c25fda9ea9a676428dbf463754c01b3e1122e2bdf2a35a5b5fd47'
PINS={'ru':'0fbbc4e6a0ca87705da65d058fe70e81b684879ab713e8d5ce884967ae06b920',
      'en':'0baab9c5692a6252000d1fa5c31a1227305a25273d3bc8251c6983b7477da0c8'}
V='rpyc-7.4.11.2266-unlocked-literals-menu-selfref-v2'
ZHENYA_BASE='game/scenario/zhenya.rpyc'
ZHENYA_TRANSLATED='game/tl/english/scenario/zhenya.rpyc'
ZHENYA_PINS={
    'ru':'f793e0113aac2c303723883f494470e296c74cfe6b2099c6edab7344e467b804',
    'en':'3810e5283216146e26e66c064203c2aeb6bfb01e4ae504edacdb0c003d1e9f65',
}
ZHENYA_SIZE=442473
ZHENYA_ROLES={'pi2':'pi','pi3':'pi','pi4':'pi','uv2':'uv2'}


def fail():
    raise FormatError('speaker_metadata','Everlasting Summer requires exact original local declarations')


def statements(raw,cancellation):
    graph=parse_graph(_frame(raw,V).payload,cancellation,symbolic_items=True,ascii_int=True)
    for idx,node in enumerate(graph.nodes):
        if symbol(graph,idx) not in (('renpy.ast','Python'),('renpy.ast','TranslatePython')):continue
        data=(attrs(graph,idx) or {}).get('code')
        if data is None:continue
        code=graph.nodes[data[0]]
        if code.state is None or len(graph.nodes[code.state].children)<2:continue
        loc=graph.nodes[code.state].children[1]; leaf=scalar(graph,loc)
        text=_text_name(graph.nodes[leaf if leaf is not None else loc])
        if text:yield idx,text


def labels(media,table,locale,cancellation=None,*,zhenya=False,ui_table=False,english_role=False):
    if sha256(media).hexdigest()!=MEDIA:fail()
    if ui_table:
        check_table(table,locale,cancellation if cancellation is not None else Cancellation())
    elif sha256(table).hexdigest()!=PINS[locale]:fail()
    values={}; authored={}
    for i,text in statements(table,cancellation):
        if i!=28:continue
        body=ast.parse(text).body
        if not body or not isinstance(body[0],ast.Assign) or len(body[0].targets)!=1:fail()
        item=body[0]; key=item.targets[0]
        native=EXTRA.get(locale,{}).get('native_table_code',locale)
        if not isinstance(key,ast.Name) or key.id!='translation_'+native or not isinstance(item.value,ast.Dict):fail()
        duplicates=set(EXTRA.get(locale,{}).get('duplicate_key_sha256',[]))
        for left,right in zip(item.value.keys,item.value.values,strict=True):
            if isinstance(left,ast.Constant) and type(left.value) is str and isinstance(right,ast.Constant) and type(right.value) is str:
                if sha256(left.value.encode('utf-8')).hexdigest() in duplicates:continue
                if left.value in values:fail()
                values[left.value]=right.value
    for index,source in statements(media,cancellation):
        if not 6685<=index<=8927 or not source.startswith('names['):continue
        tree=ast.parse(source).body
        if len(tree)!=1 or not isinstance(tree[0],ast.Assign) or len(tree[0].targets)!=1:fail()
        left,right=tree[0].targets[0],tree[0].value
        if (not isinstance(left,ast.Subscript) or not isinstance(left.value,ast.Name) or left.value.id!='names'
                or not isinstance(left.slice,ast.Constant) or type(left.slice.value) is not str or not left.slice.value.isascii()
                or not isinstance(right,ast.Subscript) or not isinstance(right.value,ast.Name) or right.value.id!='translation_new'
                or not isinstance(right.slice,ast.Constant) or type(right.slice.value) is not str):fail()
        alias,key=left.slice.value,right.slice.value
        if alias in authored:fail()
        authored[alias]=key
    matched={alias:values[key] for alias,key in authored.items() if key in values and values[key] and values.get(alias)==values[key]}
    count=EXTRA[locale]['matched_actors'] if locale in EXTRA else {'ru':39,'en':38}[locale]
    if len(matched)!=count:fail()
    if english_role:
        key = authored.get('mzp')
        chosen, fallback = values.get('mzp'), values.get(key)
        if (locale!='en' or not ui_table or key!='pika' or not chosen or not fallback
                or chosen.casefold()!=fallback.casefold() or 'mzp' in matched):
            fail()
        matched['mzp'] = chosen
    projected = distinguish(matched)
    if zhenya:
        for alias, source in ZHENYA_ROLES.items():
            value = values.get(source)
            if alias in projected or not value or values.get(alias) != value:
                fail()
            # The three roles share the native Pioneer label. Retain
            # distinct IDs without renaming any pre-existing source label.
            projected[alias] = f'{value} [{alias}]' if alias.startswith('pi') else value
        if len(set(projected.values())) != len(projected):
            fail()
    return projected


def cover(media,table):return MAGIC+struct.pack('<II',len(media),len(table))+media+table


def split(raw):
    start=len(MAGIC)+8
    if type(raw) is not bytes or not start<len(raw)<=32*1024**2 or not raw.startswith(MAGIC):fail()
    a,b=struct.unpack_from('<II',raw,len(MAGIC));mid=start+a;end=mid+b
    if a!=42168 or b not in (10060,9886) or end>=len(raw):fail()
    return raw[start:mid],raw[mid:end],raw[end:]


class EverlastingActor:
    api_version=1
    version='1.0.0'
    format_id=FORMAT
    can_write=True

    def __init__(self,cancellation=None):self.cancellation=cancellation

    @staticmethod
    def validate_config(config):
        if (not isinstance(config,Mapping) or set(config)-{'locale','zhenya_roles','ui_table','english_role'} or 'locale' not in config
                or 'ui_table' in config and config['ui_table'] is not True
                or 'english_role' in config and (config['english_role'] is not True
                    or config.get('locale')!='en' or config.get('ui_table') is not True)
                or type(config['locale']) is not str or config['locale'] not in (PINS.keys() | EXTRA.keys())
                or config['locale'] in EXTRA and (not config.get('ui_table') or 'zhenya_roles' in config)
                or 'zhenya_roles' in config and config['zhenya_roles'] is not True):
            raise FormatError('config','Select the exact native Everlasting Summer source locale')

    def parse(self,raw,config):
        self.validate_config(config)
        locale=config['locale']; zhenya=config.get('zhenya_roles',False)
        if config.get('ui_table',False):
            names,_,native=split_actor_document(raw,locale,english_role=config.get('english_role',False))
            if not zhenya:
                names={alias:value for alias,value in names.items() if alias not in ZHENYA_ROLES}
        else:
            media,table,native=split(raw)
            names=labels(media,table,locale,self.cancellation,zhenya=zhenya)
        doc=EditableCompiledRpycLiterals(self.cancellation).parse(native,{'variant':V})
        units=tuple(replace(unit,speaker=names.get(unit.speaker,unit.speaker)) for unit in doc.units)
        return Document(FORMAT,raw,units,None,doc.diagnostics)

    def render(self,document,translations,config):
        if type(document) is not Document or document.format_id!=FORMAT or document!=self.parse(document.raw,config):
            raise FormatError('snapshot','Expected original exact Everlasting Summer projection')
        if config.get('ui_table',False):
            _,header,native=split_actor_document(document.raw,config['locale'],english_role=config.get('english_role',False))
        else:
            media,table,native=split(document.raw)
            header=cover(media,table)
        if config.get('zhenya_roles') and sha256(native).hexdigest()!=ZHENYA_PINS[config['locale']]:
            fail()
        codec=EditableCompiledRpycLiterals(self.cancellation); cfg={'variant':V}
        return header+codec.render(codec.parse(native,cfg),translations,cfg)

    def with_cancellation(self,cancellation):
        if callable(getattr(cancellation,'check',None)):return type(self)(cancellation)
        if callable(cancellation):return type(self)(Cancellation(cancellation))
        raise FormatError('contract','Cancellation requires a checker or predicate')

    def parse_with_cancellation(self,raw,config,cancellation):return self.with_cancellation(cancellation).parse(raw,config)

    def render_with_cancellation(self,document,translations,config,cancellation):
        return self.with_cancellation(cancellation).render(document,translations,config)


class EverlastingActorFiles:
    api_version=2
    codec_id=PACKAGE
    version='1.0.0'
    can_write=True

    def __init__(self,cancellation=None):
        self.cancel=cancellation if cancellation is not None else Cancellation()
        self.io=RPA3Python2ArchiveCodec(self.cancel)
        self.actor_header_cache=None

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config)-{'locale','zhenya_witness','ui_table','english_role'} or 'locale' not in config
                or 'ui_table' in config and config['ui_table'] is not True
                or 'english_role' in config and (config['english_role'] is not True
                    or config.get('locale')!='en' or config.get('ui_table') is not True)
                or 'zhenya_witness' in config and (config['locale'] != 'en' or config['zhenya_witness'] is not True)):
            raise GameAssetError('config','Expected exact Everlasting Summer locale')
        try:EverlastingActor.validate_config({key:config[key] for key in ('locale','ui_table','english_role') if key in config})
        except FormatError as error:raise GameAssetError('config','Expected exact Everlasting Summer locale') from error

    def validate_context(self,config,*,context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale!=config['locale']:
            raise GameAssetError('source_locale','Select the matching Everlasting Summer source language')

    def validate_table(self,raw,locale,ui_table):
        if ui_table:
            try:
                check_table(raw,locale,self.cancel)
            except FormatError as error:
                raise GameAssetError('source_fingerprint','Everlasting Summer table changed outside qualified UI values') from error
        elif sha256(raw).hexdigest()!=PINS[locale]:
            raise GameAssetError('source_fingerprint','Everlasting Summer dependencies changed')

    def identify(self,sources,config,context):
        self.validate_context(config,context=context)
        witness = config.get('zhenya_witness',False)
        extra=EXTRA.get(config['locale'])
        count=extra['scene_count'] if extra else {'ru':13,'en':14}[config['locale']]
        subset=capture(sources,count+2+int(witness))
        locale=config['locale']; table_path=LOCALE_PATH[locale]; paths=(MEDIA_PATH,table_path)
        if witness:paths += (ZHENYA_BASE,)
        if not set(paths)<=subset.keys():raise GameAssetError('sources','Expected exact Everlasting Summer locale dependencies')
        expected=f"game/tl/{extra['folder']}/scenario/" if extra else (
            'game/scenario/' if locale=='ru' else 'game/tl/english/scenario/')
        scripts=sorted(subset.keys()-set(paths))
        if len(scripts)!=count or any(not name.startswith(expected) or not name.endswith('.rpyc') for name in scripts):
            raise GameAssetError('sources','Expected exact collection of Everlasting Summer scene files')
        for i,(name,stream) in enumerate(subset.items()):
            if any(aliases(stream,other) for other in list(subset.values())[i+1:]):
                raise GameAssetError('stream','Expected distinct Everlasting Summer scene streams')
        sizes={'ru':10060,'en':9886}
        ui_table=config.get('ui_table',False)
        table_size=length(subset[table_path])
        table_size_ok=0 < table_size <= TABLE_LIMIT if ui_table else table_size==sizes[locale]
        if length(subset[MEDIA_PATH])!=42168 or not table_size_ok:
            raise GameAssetError('sources','Unexpected Everlasting Summer dependency extents')
        media=self.io.read(subset[MEDIA_PATH],0,42168); table=self.io.read(subset[table_path],0,table_size)
        if sha256(media).hexdigest()!=MEDIA:
            raise GameAssetError('source_fingerprint','Everlasting Summer dependencies changed')
        if not ui_table:
            self.validate_table(table,locale,False)
        if witness:
            base = subset[ZHENYA_BASE]
            if length(base) != ZHENYA_SIZE or sha256(self.io.read(base,0,ZHENYA_SIZE)).hexdigest() != ZHENYA_PINS['ru']:
                raise GameAssetError('source_fingerprint','Everlasting Summer base side-story declarations changed')
        if ui_table:
            # Cosmetic UI edits leave the synthetic bytes of untargeted scenes intact.
            english_role=config.get('english_role',False)
            key=(locale,english_role,sha256(table).digest())
            cached=self.actor_header_cache
            if cached is not None and cached[0]==key:
                header=cached[1]
            else:
                try:
                    roles=labels(media,table,locale,self.cancel,zhenya=extra is None,ui_table=True,english_role=english_role)
                    header=actor_header(roles,locale,english_role=english_role)
                except FormatError as error:
                    raise GameAssetError('source_fingerprint','Everlasting Summer actor declarations changed') from error
                self.actor_header_cache=(key,header)
        else:
            header=cover(media,table)
        members=[]
        for name in sorted(subset):
            size=length(subset[name]); added=0 if name in paths else len(header)
            if not 1<=size<=16*1024**2:raise GameAssetError('limit','Everlasting Summer source exceeds bounds')
            members.append(ArchiveMember(name,name,size+added))
        return subset,paths,header,ArchiveIndex(self.codec_id,tuple(members))

    def inspect(self,sources,config,*,context):return self.identify(sources,config,context)[-1]

    def read_member(self,sources,index,member_key,output,config,*,context):
        src,metadata,envelope,actual=self.identify(sources,config,context)
        if type(index) is not ArchiveIndex or index!=actual:raise GameAssetError('snapshot','Scene index changed')
        member=actual.member(member_key)
        if any(aliases(output,stream) for stream in src.values()):raise GameAssetError('stream','Scene output aliases source')
        stream=src[member.name]; self.io.output(stream,output)
        if member.name not in metadata:self.io.write(output,envelope)
        self.io.copy(stream,0,length(stream),output)

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        src,metadata,envelope,actual=self.identify(sources,config,context)
        if type(index) is not ArchiveIndex or index!=actual:raise GameAssetError('snapshot','Scene index changed')
        edits=capture(replacements,len(src)); results=capture(outputs,len(src))
        table=LOCALE_PATH[config['locale']]
        editable=src.keys()-set(metadata)
        if config.get('ui_table',False):
            editable.add(table)
        if set(results)!=set(src) or not edits.keys()<=editable:
            raise GameAssetError('sources','Cannot replace Everlasting Summer metadata')
        for idx,out in enumerate(results.values()):
            others=[*list(results.values())[idx+1:],*src.values(),*edits.values()]
            if any(aliases(out,stream) for stream in others) or out.tell()!=0 or length(out):
                raise GameAssetError('stream','Expected distinct empty scene outputs')
        if table in edits:
            size=length(edits[table])
            if not 0 < size <= TABLE_LIMIT:
                raise GameAssetError('limit','Everlasting Summer locale table exceeds bounds')
            self.validate_table(self.io.read(edits[table],0,size),config['locale'],True)
        for name,source in src.items():
            self.cancel.check()
            if name not in edits:self.io.copy(source,0,length(source),results[name]); continue
            changed=edits[name]; size=length(changed)
            if name==table:
                self.io.copy(changed,0,size,results[name]); continue
            if not len(envelope)<size<=32*1024**2 or self.io.read(changed,0,len(envelope))!=envelope:
                raise GameAssetError('source_fingerprint','Edited scene metadata does not match its source')
            self.io.copy(changed,len(envelope),size-len(envelope),results[name])


