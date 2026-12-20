# SPDX-License-Identifier: GPL-3.0-only
"""Expose one exact empty English CSV cell using its authored scenario operand."""

from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
import csv
import re

from plugins.vn_unity_container.archive import _aliases, _size
from plugins.vn_unity_container.freeze import mapping
from plugins.vn_unity_container.love_money_package import LOCALIZATION, SCENARIO, LoveMoneyPackage, fail
from plugins.vn_unity_container.love_money_text import MAGIC, OBJECT_LIMIT, plain, project, unpack, valid_edit
from plugins.vn_unity_container.simple_textasset import decode, encode
from plugins.vn_unity_container.snapshot import same
from scriptneko.sdk import ArchiveIndex, Document, FormatError, GameAssetError, NativePackageContext, Unit


ARCHIVE = 'vn_love_money_english_fallback:linked-empty-english-cell'
FORMAT = 'vn_love_money_english_fallback:empty-english-cell'
VARIANT = 'love-money-unity6-english-fallback-text23322-v1'
SCENE = 'el/day28.csv'
ROW = 'text23322'
LINE_PIN = '86a9397267f1a4bf11c45cf1e4bee802e7546eb350eadf6e93be65398e9573f6'
PATTERN = re.compile(r'[ \t]*text23322:[ \t]+"((?:\\.|[^"\\])*)"[ \t]*')
CSV_PATTERN = re.compile(r'(?m)^text23322;([^\r\n]*)(?=\r?$)')


def configured(config):
    if not isinstance(config,Mapping) or dict(config)!={'variant':VARIANT}:
        raise FormatError('config','Select the exact empty English scenario cell')


def parse_data(raw):
    localization,scenario = unpack(raw)
    native,source = decode(localization),decode(scenario)
    lines = [line for line in source.text.splitlines() if line.lstrip().startswith(ROW+':')]
    if native.prefix!=source.prefix or len(lines)!=1 or sha256(lines[0].encode('utf-8')).hexdigest()!=LINE_PIN:
        raise FormatError('snapshot','The exact scenario fallback line changed')
    fallback = PATTERN.fullmatch(lines[0])
    field = tuple(CSV_PATTERN.finditer(native.text))
    if fallback is None or len(field)!=1 or not plain(fallback[1]):
        raise FormatError('snapshot','The link between the English cell and authored scenario changed')
    match, = field
    try:
        row, = csv.reader([match[0]],delimiter=';',strict=True)
    except (ValueError,csv.Error) as error:
        raise FormatError('metadata','Invalid English translation cell') from error
    if len(row)!=2 or row[0]!=ROW:
        raise FormatError('metadata','The native English row no longer has the documented fields')
    cell = row[1]
    if cell and (not cell.startswith('"') or not cell.endswith('"') or not valid_edit(fallback[1],cell[1:-1])):
        raise FormatError('literal','The localized cell must preserve the authored scenario controls')
    return native,scenario,match.span(1),fallback[1],cell[1:-1] if cell else None


def replace_field(raw,value):
    native,scenario,(start,end),fallback,_ = parse_data(raw)
    if len(value)>65536 or not valid_edit(fallback,value):
        raise FormatError('literal','The localized cell must preserve the authored scenario controls')
    cell = '"' + ('"'+value+'"').replace('"','""') + '"'
    return project(encode(native,native.text[:start]+cell+native.text[end:]),scenario)


class EnglishFallbackText:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    validate_config = staticmethod(configured)

    def parse(self,raw,config):
        configured(config)
        _,_,_,fallback,current = parse_data(raw)
        return Document(self.format_id,raw,(Unit(ROW,current or fallback,order=0),),None)

    def render(self,document,translations,config):
        configured(config)
        try:
            changes = mapping(translations,1)
        except ValueError as error:
            raise FormatError('mapping','Expected one bounded localized field') from error
        if type(document) is not Document or not same(self.parse(document.raw,config),document) or set(changes)-{ROW}:
            raise FormatError('snapshot','Expected the original empty English field projection')
        value = changes.get(ROW)
        if value is None or value==document.units[0].source:
            return document.raw
        if type(value) is not str:
            raise FormatError('literal','The localized field must be text')
        return replace_field(document.raw,value)


class EnglishFallbackArchive(LoveMoneyPackage):
    codec_id = ARCHIVE

    @staticmethod
    def validate_config(config):
        try:
            configured(config)
        except FormatError as error:
            raise GameAssetError('config','Select the exact empty English localization field') from error

    def validate_context(self,config,*,context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale!='en':
            fail('context','The exact empty cell exists in the English source branch')

    def index(self,opened):
        base = super().index(opened)
        filtered = [member for member in base.members if member.name==SCENE]
        if len(filtered)!=1:
            fail('scope','The exact English fallback scene is unavailable')
        return ArchiveIndex(self.codec_id,tuple(filtered),base.state)

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        self.validate_context(config,context=context)
        streams,sinks = self.streams(sources),self.streams(outputs)
        fresh,opened = self.checked(streams,index)
        try:
            wanted = mapping(replacements,1)
        except ValueError as error:
            raise GameAssetError('mapping','Expected one bounded English cell replacement') from error
        if (set(wanted)-{fresh.members[0].key} or any(_size(sink) for sink in sinks.values())
                or any(_aliases(sink,stream) for sink in sinks.values() for stream in streams.values())):
            fail('stream','The fallback edit needs its own native output streams')
        edits = {}
        for key,stream in wanted.items():
            if any(_aliases(stream,other) for other in (*streams.values(),*sinks.values())):
                fail('stream','The fallback replacement cannot alias a native stream')
            state = fresh.member(key).state
            native,script = self.text(opened[0],state.localized_key),self.text(opened[1],state.scenario_key)
            baseline = project(native,script)
            count = _size(stream)
            if not len(MAGIC)+20<=count<=len(MAGIC)+4+2*OBJECT_LIMIT:
                fail('limit','The English fallback replacement exceeds the native byte budget')
            payload = self.archive.bundle._read(stream,0,count)
            if self.archive.bundle._read(stream,0,count)!=payload or _size(stream)!=count:
                fail('snapshot','The English fallback replacement changed during capture')
            if payload==baseline:
                continue
            try:
                _,_,_,_,candidate = parse_data(payload)
                if candidate is None or replace_field(baseline,candidate)!=payload:
                    raise FormatError('literal','The replacement cannot change surrounding CSV bytes or the source scenario')
                localized,_ = unpack(payload)
            except FormatError as error:
                raise GameAssetError('metadata','Invalid English fallback replacement') from error
            edits[state.localized_key] = BytesIO(localized)
        self.archive.rebuild(streams[LOCALIZATION],opened[0][0],edits,sinks[LOCALIZATION],self.config)
        self.archive.rebuild(streams[SCENARIO],opened[1][0],{},sinks[SCENARIO],self.config)
        self.checked(streams,index)
