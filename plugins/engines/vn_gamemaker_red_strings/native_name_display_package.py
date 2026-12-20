# SPDX-License-Identifier: GPL-3.0-only
"""Unregistered atomic native dialogue/UI/name-display package candidate.

348 physical sources: the qualified320 text files, data.win and27 nonempty INIs.
The splash is independent. The empty savedata.ini is untouched outside export.
No game or bytecode is executed.
"""
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from types import MappingProxyType
import json,re
from scriptneko.sdk import ArchiveIndex,ArchiveMember,GameAssetError,NativePackageContext,FormatError
from .native_safety import configuration,mapping,same
from .japanese_pair import aliases as stream_aliases
from .native_text_group import NativeDialogueChoiceGroup
from .native_four_caption_archive import NativeFourCaptionUiAndAtlasArchive,VARIANT as UI_VARIANT
from .native_dialogue_choices import loader_view
from .native_name_display_hook import NativeNameDisplayHook
from .native_name_aliases import NativeNameAliases,VARIANT as ALIAS_VARIANT,project,native_value
from .native_name_protected_table import NativeNameProtectedTable,VARIANT as TABLE_VARIANT,SCOPE,header,split,known_nf_links
from .native_name_raw_dialogue import NativeNameRawDialogue
from .native_testing_captions import NativeTestingCaptions,VARIANT as INI_VARIANT
from .scene_table import split as old_split
from .caption_group_growth import guard as native_guard
from .native_four_caption_archive import SCOPE as UI_SCOPE

ID='vn_gamemaker_red_strings:display-name-native-group348'
VARIANT='red-strings-native348-display-name-control-preserved-v1'
ALIAS_KEY='virtual-display-name-aliases'
ALIAS_NAME='native-name-captions.snalias'
TESTING='Bar/bar_testing.ini'
CHUNK=65536


def fail(code,message):raise GameAssetError(code,message)


@dataclass(frozen=True)
class Snapshot:
    files: tuple
    views: tuple
    context: tuple


class NativeNameDisplayPackage:
    api_version,version,can_write,batch_read_api_version=2,'1.0.0',True,1
    codec_id=ID

    def __init__(self,cancellation=None):
        self.cancellation=cancellation

    def check(self):
        if self.cancellation is not None:self.cancellation() if callable(self.cancellation) else self.cancellation.check()

    @staticmethod
    def config(config):
        try:value=configuration(config)
        except ValueError:fail('config','Unstable name-display package configuration')
        if set(value)!={'variant','source_locale'} or value['variant']!=VARIANT or type(value['source_locale']) is not str or value['source_locale'] not in SCOPE['profiles']:
            fail('config','Select the reviewed name-display package and native locale')
        return value

    def validate_config(self,config):self.config(config)

    def validate_context(self,config,*,context):
        value=self.config(config)
        if type(context) is not NativePackageContext or context.source_locale!=value['source_locale']:
            fail('context','Native source locale must match the project')

    def read(self,stream,limit):
        try:
            stream.seek(0,2);size=stream.tell()
            if type(size) is not int or not 0<=size<=limit:fail('limit','Native name-display member exceeds its bounded size')
            stream.seek(0);parts=[]
            for at in range(0,size,CHUNK):
                self.check();part=stream.read(min(CHUNK,size-at))
                if type(part) is not bytes or len(part)!=min(CHUNK,size-at):fail('stream','Native source or replacement was truncated')
                parts.append(part)
            if stream.read(1)!=b'':fail('conflict','Native source grew during capture')
            return b''.join(parts)
        except (OSError,AttributeError,TypeError,ValueError) as error:
            if isinstance(error,GameAssetError):raise
            raise GameAssetError('stream','Cannot capture native source bytes') from error

    @staticmethod
    def extra_parts(raw):
        if raw.startswith(b'\xef\xbb\xbf'):fail('encoding','Unreviewed BOM in native extra table')
        plain=[];percent=[];entered=False;seen=set();canonical={};control=[]
        for line in raw.splitlines(keepends=True):
            body=line.rstrip(b'\r\n')
            if not body:fail('structure','Unexpected empty native extra-table row')
            try:key,value=body.decode('utf8','strict').split('\t',1)
            except (ValueError,UnicodeError):fail('encoding','Invalid native extra-table row')
            if key in seen:fail('structure','Duplicate native dictionary key')
            seen.add(key)
            if key.startswith('%'):
                entered=True;percent.append(line)
                if key in SCOPE['native_name_keys']:canonical[key]=native_value(value);control.append(line)
            else:
                if entered:fail('structure','Native alias rows must form a separate leading block')
                if not line.endswith(b'\n'):fail('structure','Native alias row has no terminator')
                plain.append((key,native_value(value)))
        if set(canonical)!=set(SCOPE['native_name_keys']):fail('control','Native name-control rows are missing')
        return b''.join(percent),dict(plain),canonical,sha256(b''.join(control)).hexdigest()

    def material(self,sources,config,context):
        try:return self._material(sources,config,context)
        except FormatError as error:
            raise GameAssetError(error.diagnostic.code,'Unsupported native name-display structure') from error

    def _material(self,sources,config,context):
        value=self.config(config);self.validate_context(value,context=context)
        try:streams=mapping(sources,350)
        except ValueError:fail('sources','Unstable name-display source mapping')
        ini=set(SCOPE['nonlanguage_ini_files'])
        if len(streams)!=348 or not ini|{'data.win'}<=set(streams):fail('sources','Supply all348 declared native text/data/nonempty-INI files')
        values=list(streams.values())
        if any(stream_aliases(a,b) for i,a in enumerate(values) for b in values[i+1:]):fail('stream','Native sources must be independent')
        original={name:self.read(stream,512*1024**2 if name=='data.win' else 16*1024**2) for name,stream in streams.items()}
        text={name:raw for name,raw in original.items() if name not in ini and name!='data.win'}
        locale=value['source_locale'];facts=SCOPE['profiles'][locale];extra=f"lang_extra_{facts['suffix']}.ini"
        if extra not in text:fail('sources','Selected native extra table is missing')
        clean,alias_values,canonical,control_digest=self.extra_parts(text[extra])
        if control_digest!=facts['control_rows_sha256']:fail('control','Original percent-name control rows changed')
        text[extra]=clean
        base=NativeDialogueChoiceGroup(self.check);base_cfg={'variant':base.variant,'source_locale':locale}
        _,_,baseviews,baseindex,_=base.material({n:BytesIO(r) for n,r in text.items()},base_cfg,context)
        cached=Counter();sequence=[]
        for name in sorted(n for n in text if n.endswith('.preformat')):
            normalized,_=loader_view(text[name].decode('utf8','strict'),False);names=re.findall(r'\[NAME:([^\]]*)\]',normalized)
            cached.update(names);sequence.append((name,names))
        cached_digest=sha256(json.dumps(sequence,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
        if cached_digest!=facts['cached_NAME_sha256']:fail('control','Original cached NAME arguments or order changed')
        aliases_codec=NativeNameAliases()
        alias_view=project(canonical,cached,alias_values,locale=locale,control_digest=control_digest,cached_digest=cached_digest)
        newline='\r\n' if b'\r\n' in clean else '\n'
        if aliases_codec.native_rows(alias_view,{'variant':ALIAS_VARIANT},newline=newline)+clean!=original[extra]:
            fail('structure','Native alias prefix is not the reviewed canonical representation')
        hook=NativeNameDisplayHook();canonical_win,hooked=hook.normalize(original['data.win'])
        if bool(alias_values)!=hooked:fail('control','Native display hook and alias dictionary must be published together')
        ui=NativeFourCaptionUiAndAtlasArchive(self.check)
        _,_,uiviews,uiindex=ui.material(BytesIO(canonical_win),len(canonical_win),sha256(canonical_win).hexdigest())
        raw_scenes=[text[n] for n in sorted(text) if n.endswith('.ute')];links=known_nf_links(raw_scenes);views={};names={}
        for key,body in baseviews.items():
            if key.startswith('lang_'):
                native=old_split(body)[2];codec=NativeNameProtectedTable()
                # Only links referring to selected table rows belong in its header.
                from .native_literal_views import NativeTableLiterals
                leaf=NativeTableLiterals();doc=leaf.parse(native,{'variant':leaf.variant});rows={u.key.split('/',1)[0] for u in doc.units}
                body=header({k:v for k,v in links.items() if k in rows})+native
                codec.parse(body,{'variant':TABLE_VARIANT});names[key]=key+'.snpct'
            else:
                if key.endswith('.ute'):
                    codec=NativeNameRawDialogue();codec.parse(body,{'variant':codec.variant})
                names[key]=key
            views[key]=body
        for key,(name,body) in uiviews.items():views['ui:'+key]=body;names['ui:'+key]='native-ui/'+name
        NativeTestingCaptions().parse(original[TESTING],{'variant':INI_VARIANT})
        views['ini:'+TESTING]=original[TESTING];names['ini:'+TESTING]=TESTING
        views[ALIAS_KEY]=alias_view;names[ALIAS_KEY]=ALIAS_NAME
        members=tuple(ArchiveMember(k,names[k],len(v)) for k,v in sorted(views.items()))
        state=Snapshot(tuple((n,len(r),sha256(r).digest()) for n,r in sorted(original.items())),
                       tuple((m.key,m.name,m.size,sha256(views[m.key]).digest()) for m in members),
                       (context.source_locale,context.target_locale))
        index=ArchiveIndex(ID,members,state)
        return {'streams':streams,'original':original,'text':text,'extra':extra,'base':base,'base_cfg':base_cfg,
                'baseviews':baseviews,'baseindex':baseindex,'canonical_win':canonical_win,'ui':ui,'uiindex':uiindex,
                'views':views,'index':index,'config':value,'newline':newline,'ini_names':ini}

    @staticmethod
    def close_index(index,baseline):
        if (type(index) is not ArchiveIndex or type(index.state) is not Snapshot or not same(index,baseline)
                or type(index._members_by_key) is not MappingProxyType
                or set(index._members_by_key)!={m.key for m in index.members}
                or any(index._members_by_key[m.key] is not m for m in index.members)):
            fail('snapshot','Native name-display index changed')

    def close(self,sources,m,config,context):
        self.validate_context(config,context=context)
        try:current=mapping(sources,350)
        except ValueError:fail('sources','Native source mapping changed')
        if set(current)!=set(m['streams']) or any(current[n] is not s for n,s in m['streams'].items()):fail('sources','Native source ownership changed')
        if self.config(config)!=m['config'] or (context.source_locale,context.target_locale)!=m['index'].state.context:fail('context','Native name-display context/configuration changed')
        for n,raw in m['original'].items():
            if self.read(current[n],512*1024**2 if n=='data.win' else 16*1024**2)!=raw:fail('conflict','Native source changed during callbacks')

    def inspect(self,sources,config,*,context):
        m=self.material(sources,config,context);self.close(sources,m,config,context);return m['index']

    def checked(self,sources,index,config,context):
        m=self.material(sources,config,context);self.close_index(index,m['index']);return m

    def write(self,sink,raw):
        for at in range(0,len(raw),CHUNK):
            self.check();part=raw[at:at+CHUNK]
            if sink.write(part)!=len(part):fail('stream','Short native name-display output write')

    def read_member(self,sources,index,key,output,config,*,context):
        @contextmanager
        def opening(_):yield output
        self.read_members(sources,index,(key,),opening,config,context=context)

    def read_members(self,sources,index,keys,open_output,config,*,context):
        m=self.checked(sources,index,config,context)
        if type(keys) is not tuple or any(type(k) is not str or k not in m['views'] for k in keys) or len(set(keys))!=len(keys) or not callable(open_output):fail('member','Expected unique ordered native name-display members')
        for key in keys:
            with open_output(key) as sink:
                if any(stream_aliases(sink,s) for s in m['streams'].values()):fail('stream','Member output aliases a native source')
                sink.seek(0,2)
                if sink.tell()!=0:fail('stream','Member outputs must initially be empty')
                self.write(sink,m['views'][key])
        self.close_index(index,m['index']);self.close(sources,m,config,context)

    @staticmethod
    def verify_view(codec,before,after,config):
        try:
            original=codec.parse(before,config);candidate=codec.parse(after,config)
            if (tuple(u.key for u in original.units)!=tuple(u.key for u in candidate.units)
                    or codec.render(original,{u.key:u.source for u in candidate.units},config)!=after):
                fail('metadata','Native replacement changed protected source identity or controls')
        except FormatError as error:
            raise GameAssetError(error.diagnostic.code,'Invalid native display-name replacement') from error

    @staticmethod
    def collision_guard(results,canonical_win,active_aliases):
        if not active_aliases:return
        protected={key.casefold() for key in active_aliases}
        prefixes=SCOPE['ini_lookup_key_prefixes'];literal=set(SCOPE['ini_lookup_literal_keys'])
        for name in SCOPE['nonlanguage_ini_files']:
            try:text=results[name].decode('utf-8-sig','strict')
            except UnicodeError:fail('encoding','INI collision guard requires reviewed UTF-8 sources')
            for line in text.splitlines():
                if '=' not in line or line.lstrip().startswith((';','#')):continue
                key,value=line.split('=',1)
                if key in literal or any(re.fullmatch(re.escape(p)+r'[0-9]+',key) for p in prefixes):
                    if value.strip().strip('"').casefold() in protected:fail('alias_collision','INI translation input collides with an active display-name key')
        _,records,_=native_guard(canonical_win,UI_SCOPE)
        if any(records[i][1].decode('utf8').casefold() in protected for i in SCOPE['ini_default_string_ids']):
            fail('alias_collision','Native INI fallback text collides with an active display-name key')

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        m=self.checked(sources,index,config,context)
        try:targets=mapping(replacements,len(m['views']));sinks=mapping(outputs,350)
        except ValueError:fail('mapping','Unstable native name-display targets/outputs')
        if set(targets)-set(m['views']) or set(sinks)!=set(m['streams']):fail('sources','Native name-display rebuild requires its exact348-file output graph')
        allstreams=[*m['streams'].values(),*targets.values(),*sinks.values()]
        if any(stream_aliases(a,b) for i,a in enumerate(allstreams) for b in allstreams[i+1:]):fail('stream','Native sources, replacements and outputs must be independent')
        for sink in sinks.values():
            sink.seek(0,2)
            if sink.tell()!=0:fail('stream','Native outputs must initially be empty')
        captured={}
        for key,stream in targets.items():
            body=self.read(stream,128*1024**2 if key.startswith('ui:texture-') else 16*1024**2)
            if self.read(stream,len(body))!=body:fail('conflict','Native replacement changed during capture')
            captured[key]=body
        text_targets={};ui_targets={};alias_view=captured.get(ALIAS_KEY,m['views'][ALIAS_KEY]);testing=captured.get('ini:'+TESTING,m['original'][TESTING])
        for key,body in captured.items():
            if key.startswith('ui:'):ui_targets[key[3:]]=BytesIO(body)
            elif key==ALIAS_KEY:self.verify_view(NativeNameAliases(),m['views'][key],body,{'variant':ALIAS_VARIANT})
            elif key.startswith('ini:'):self.verify_view(NativeTestingCaptions(),m['views'][key],body,{'variant':INI_VARIANT})
            elif key.startswith('lang_'):
                self.verify_view(NativeNameProtectedTable(),m['views'][key],body,{'variant':TABLE_VARIANT})
                text_targets[key]=BytesIO(old_split(m['baseviews'][key])[0]+split(body)[2])
            else:text_targets[key]=BytesIO(body)
        native_text_outputs={n:BytesIO() for n in m['text']}
        m['base'].rebuild({n:BytesIO(r) for n,r in m['text'].items()},m['baseindex'],text_targets,native_text_outputs,m['base_cfg'],context=context)
        results={n:out.getvalue() for n,out in native_text_outputs.items()}
        output=BytesIO();m['ui'].rebuild(BytesIO(m['canonical_win']),m['uiindex'],ui_targets,output,{'variant':UI_VARIANT});canonical_win=output.getvalue()
        results.update({n:m['original'][n] for n in m['ini_names']});results[TESTING]=testing
        aliases=NativeNameAliases().aliases(alias_view,{'variant':ALIAS_VARIANT});self.collision_guard(results,canonical_win,aliases)
        results[m['extra']]=NativeNameAliases().native_rows(alias_view,{'variant':ALIAS_VARIANT},newline=m['newline'])+results[m['extra']]
        results['data.win']=NativeNameDisplayHook().apply(canonical_win) if aliases else canonical_win
        # Full private fresh projection closes aliases, controls, code hooks,
        # source actors, markers, images and every unchanged view together.
        fresh=self.material({n:BytesIO(r) for n,r in results.items()},config,context)
        if fresh['views']!={k:captured.get(k,v) for k,v in m['views'].items()}:fail('identity','Fresh native name-display views differ from requested targets')
        self.close_index(index,m['index']);self.close(sources,m,config,context)
        for name,sink in sinks.items():self.write(sink,results[name])
        self.close_index(index,m['index']);self.close(sources,m,config,context)
