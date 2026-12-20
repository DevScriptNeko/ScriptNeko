# SPDX-License-Identifier: GPL-3.0-only
"""Private Sekimeiya choice editor projection and archive merge."""

import ast
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

from .archive import HEADER_SIZE, aliases, length
from .compiled import _controls
from .compiled_ui import CompiledDisplayText
from .sekimeiya_names import ARCHIVE_CONFIG, SekimeiyaSpeakerArchive
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Cancellation, Document, FormatError, GameAssetError, Unit

from . import sekimeiya_choice_screen as native
from .sekimeiya_question_fields import unpack_questions


ARCHIVE_CODEC='vn_renpy_container:sekimeiya-choice-projection-rpa'
FORMAT='vn_renpy_container:sekimeiya-choice-captions'
VARIANT='sekimeiya-bounded-question-caption-projection-v1'
VIRTUAL_KEY='sekimeiya-choice-captions'
VIRTUAL_NAME='scriptneko-sekimeiya-choice-captions.json'
STOCK_SCREEN='scripts/screens.rpyc'
STOCK_QUESTIONS='scripts/player_questions.rpyc'
SOURCE_PIN='616b36117c0f6a78bc3f1532b6ba7f7cfe94faaeac41f779bb9a36a4972d4d22'
LOCATION_FILE_PIN='6aa9d454494053d1704410250778dfcc625663682ef584d2331b52b88072c989'
MAX_PROJECTION=256*1024
STOCK_LENGTH=15_747_158
STOCK_BODY='58c5217def9e0b8c7eea7f7d449a44794d0fec84244382313a3199ece4bc9e09'
SCREEN_EXTENT=(14_369_384,200_076)


def compact(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':'))


def capture(raw):
    if type(raw) is not bytes or not 1<=len(raw)<=MAX_PROJECTION:
        raise FormatError('choice_scope','The caption table has an unsupported size')
    try:
        rows=json.loads(raw)
        if not isinstance(rows,list) or len(rows)!=196:
            raise ValueError('Expected every admitted choice')
        sources,edited={},{}
        for row in rows:
            if not isinstance(row,list) or len(row)!=3 or any(type(column) is not str for column in row):
                raise ValueError('A caption row is invalid')
            key,original,resolved=row
            controls=_controls(original)
            if (key in sources or not original.strip() or not resolved.strip() or len(resolved.encode())>512
                    or controls is None or controls!=_controls(resolved)):
                raise ValueError('A caption or its native formatting changed')
            sources[key]=original
            edited[key]=resolved
        if (list(sources)!=sorted(sources) or sha256(compact(list(sources.items())).encode()).hexdigest()!=SOURCE_PIN
                or projection(sources,edited)!=raw):
            raise ValueError('A caption source identity or table ordering changed')
    except (ValueError,UnicodeError) as fault:
        raise FormatError('choice_scope','A caption lookup or its formatting changed') from fault
    return sources,edited


def projection(source,edits):
    return (compact([[key,label,edits.get(key,label)] for key,label in sorted(source.items())])+'\n').encode('utf-8')


class SekimeiyaChoiceCaptions:
    format_id=FORMAT
    version='1.0.0'
    api_version=1

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!={'variant':VARIANT}:
            raise FormatError('config','Use the exact Sekimeiya question caption recipe')

    def parse(self,raw,config):
        self.validate_config(config)
        _,values=capture(raw)
        return Document(FORMAT,raw,tuple(Unit(key,value,order=order) for order,(key,value) in enumerate(values.items())),None)

    def render(self,document,translations,config):
        if type(document) is not Document or self.parse(document.raw,config)!=document or not isinstance(translations,Mapping):
            raise FormatError('choice_scope','The caption editor snapshot changed')
        source,values=capture(document.raw)
        if not translations.keys()<=source.keys():
            raise FormatError('choice_scope','An edit targets an unknown question caption')
        targets=values|dict(translations)
        if targets==values:
            return document.raw
        result=projection(source,targets)
        if self.parse(result,config).units!=tuple(replace(unit,source=targets[unit.key]) for unit in document.units):
            raise FormatError('choice_scope','Rendered caption units changed unexpectedly')
        return result


def source_choices(raw,cancellation):
    manifest=(Path(__file__).resolve().parent/'sekimeiya_choice_locations.json').read_bytes()
    if sha256(manifest).hexdigest()!=LOCATION_FILE_PIN:
        raise GameAssetError('source_fingerprint','Compiled question location table changed')
    locations=json.loads(manifest)['question_location_by_id_sha256']
    _,question,_,_=unpack_questions(raw,cancellation)
    parsed=ast.parse(question.decode('utf-8'))
    choices={}
    for item in parsed.body:
        if not (isinstance(item,ast.Assign) and isinstance(item.value,ast.Call)): continue
        lhs,=item.targets
        if not (isinstance(lhs,ast.Subscript) and isinstance(lhs.value,ast.Name) and lhs.value.id=='c5_answers'):continue
        name=ast.literal_eval(lhs.slice)
        location=locations.get(sha256(name.encode()).hexdigest())
        if location is None:continue
        if not isinstance(item.value.func,ast.Name) or item.value.func.id!='PlayerQuestion':
            raise GameAssetError('source_fingerprint','A protected question definition differs')
        fields={arg.arg:arg.value for arg in item.value.keywords}
        if ast.literal_eval(fields['type'])!='choice':
            raise GameAssetError('source_fingerprint','A protected question is not a menu')
        for option in fields['choices'].elts:
            caption,value=ast.literal_eval(option)
            identity=tuple(location),value
            key=sha256(compact(identity).encode()).hexdigest()
            if key in choices:
                raise GameAssetError('source_fingerprint','Duplicate question caption identity')
            choices[key]=identity,caption
    labels={key:caption for key,(_,caption) in choices.items()}
    capture(projection(labels,{}))
    return choices


class SekimeiyaChoiceArchive:
    codec_id=ARCHIVE_CODEC
    version='1.0.0'
    api_version=1
    can_write=True

    def __init__(self,cancellation=None):
        self.cancellation=cancellation if cancellation is not None else Cancellation()
        self.parent=SekimeiyaSpeakerArchive(self.cancellation)
        self.native=self.parent.native

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or set(config)!={'variant','ui'} or config['variant']!=VARIANT:
            raise GameAssetError('config','Use the exact Sekimeiya archive and screen editor recipe')
        CompiledDisplayText().validate_config(config['ui'])

    def member_data(self,source,index,name):
        member,=(member for member in index.members if member.name==name)
        buffer=BytesIO()
        self.parent.read_member(source,index,member.key,buffer,ARCHIVE_CONFIG)
        return member,buffer.getvalue()

    def inspect(self,source,config):
        self.validate_config(config)
        count=length(source)
        original=count==STOCK_LENGTH and self.native.copy(source,0,count).hex()==native.ARCHIVE_PIN
        rebuilt=count>STOCK_LENGTH and self.native.copy(source,HEADER_SIZE,STOCK_LENGTH-HEADER_SIZE).hex()==STOCK_BODY
        if not (original or rebuilt):
            raise GameAssetError('source_fingerprint','Expected the original Sekimeiya archive or its verified append-only output')
        parent=self.parent.inspect(source,ARCHIVE_CONFIG)
        _,questions=self.member_data(source,parent,STOCK_QUESTIONS)
        routes=source_choices(questions,self.cancellation)
        labels={key:caption for key,(_,caption) in routes.items()}
        updated={}
        screen_view=None
        member,raw=self.member_data(source,parent,STOCK_SCREEN)
        if not original and sha256(raw).hexdigest()!=native.SCREEN:
            try:
                screen_view,updated=self.inspect_screen(source,raw,routes,config['ui'])
            except (KeyError,ValueError,FormatError) as error:
                raise GameAssetError('screen','The installed screen is outside its exact caption and UI scope') from error
        payload=projection(labels,updated)
        virtual=ArchiveMember(VIRTUAL_KEY,VIRTUAL_NAME,len(payload))
        views=tuple(ArchiveMember(row.key,row.name,len(screen_view),row.state)
                    if row is member and screen_view is not None else row for row in parent.members)
        return ArchiveIndex(ARCHIVE_CODEC,(*views,virtual),(parent,payload,routes,screen_view))

    def inspect_screen(self,source,raw,routes,ui):
        frame,node=native.slot(raw,expected_structure=None)
        if node.value==native.DISPLAY:
            return None,{}
        structure=sha256(frame.inactive+frame.payload[:node.start]+frame.payload[node.stop:]+frame.trailer).hexdigest()
        admitted={identity:caption for identity,caption in routes.values()}
        changes=native.readback(raw,admitted,structure)
        known={identity:key for key,(identity,_) in routes.items()}
        archived=self.native.read(source,*SCREEN_EXTENT)
        if sha256(archived).hexdigest()!=native.SCREEN:
            raise GameAssetError('screen','The exact original screen is absent')
        parent=native.repack(frame,node,native.DISPLAY)
        archived_frame=native._frame(archived,native.DIALECT)
        if native._frame(parent,native.DIALECT)==archived_frame:
            parent=archived
        codec=CompiledDisplayText()
        before,after=codec.parse(archived,ui),codec.parse(parent,ui)
        if (tuple(u.key for u in before.units)!=tuple(u.key for u in after.units) or
                codec.render(before,{u.key:u.source for u in after.units},ui)!=parent):
            raise GameAssetError('screen','The reconstructed original editor view differs')
        return parent,{known[identity]:value for identity,value in changes.items()}

    def checked(self,source,index,config):
        if type(index) is not ArchiveIndex or index.codec_id!=ARCHIVE_CODEC:
            raise GameAssetError('index','Expected the original virtual question archive snapshot')
        fresh=self.inspect(source,config)
        if fresh!=index or fresh.state[1:]!=index.state[1:]:
            raise GameAssetError('snapshot','Sekimeiya question archive changed')
        return fresh.state

    def read_member(self,source,index,key,output,config):
        parent,payload,_,screen=self.checked(source,index,config)
        if screen is not None and index.member(key).name==STOCK_SCREEN:
            self.native.output(source,output)
            self.native.write(output,screen)
            return
        if key!=VIRTUAL_KEY:
            return self.parent.read_member(source,parent,key,output,ARCHIVE_CONFIG)
        self.native.output(source,output)
        self.native.write(output,payload)

    def rebuild(self,source,index,replacements,output,config):
        parent,_,routes,_=self.checked(source,index,config)
        if length(source)!=STOCK_LENGTH:
            raise GameAssetError('source_fingerprint','Use the original Sekimeiya archive for editing')
        self.native.output(source,output)
        if not isinstance(replacements,Mapping) or len(replacements)>len(index.members):
            raise GameAssetError('mapping','Expected bounded native question archive replacements')
        native_files=dict(replacements)
        stream=native_files.pop(VIRTUAL_KEY,None)
        if stream is not None:
            if aliases(stream,source) or aliases(stream,output):
                raise GameAssetError('stream','The caption stream must be independent')
            stream.seek(0)
            source_labels,updates=capture(stream.read(MAX_PROJECTION+1))
            editions={routes[key][0]:value for key,value in updates.items() if value!=source_labels[key]}
            if editions:
                item,screen=self.member_data(source,parent,STOCK_SCREEN)
                self.add_caption_edit(native_files,item,screen,editions,routes,config['ui'])
        return self.parent.rebuild(source,parent,native_files,output,ARCHIVE_CONFIG)

    def add_caption_edit(self,replacements,member,stock,editions,routes,ui):
        existing=replacements.get(member.key)
        approved=stock
        if existing is not None:
            fmt=CompiledDisplayText()
            existing.seek(0)
            approved=existing.read(2*1024**2+1)
            before,right=fmt.parse(stock,ui),fmt.parse(approved,ui)
            if tuple(unit.key for unit in before.units)!=tuple(unit.key for unit in right.units):
                raise GameAssetError('screen','Unsupported existing Sekimeiya screen edits')
            if fmt.render(before,{unit.key:unit.source for unit in right.units},ui)!=approved:
                raise GameAssetError('screen','Noncanonical existing Sekimeiya screen edits')
        frame,node=native.slot(approved,expected_structure=None)
        structure=sha256(frame.inactive+frame.payload[:node.start]+frame.payload[node.stop:]+frame.trailer).hexdigest()
        captions={identity:caption for identity,caption in routes.values()}
        replacements[member.key]=BytesIO(native.apply_rendered_screen(approved,captions,editions,structure))
