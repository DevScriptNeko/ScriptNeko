# SPDX-License-Identifier: GPL-3.0-only
"""Edit the strict native KAG name, choice and interface dictionaries."""
from collections.abc import Mapping
from hashlib import sha256
import re
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit
from .kunado_dictionary import PUNCTUATION, Scanner
from .kunado_punctuation import LOCAL_PUNCTUATION, MARKERS
from . import kunado_language_picker as picker


FORMAT = 'vn_kirikiri:kunado-display-table'
TABLES = ('_nameLang','_selectLang','_systemLang','_musicLang','_titleLang')
LIMIT = 128*1024
ALPHABET = PUNCTUATION+MARKERS+'&【】'+LOCAL_PUNCTUATION
KEY = re.compile(r'[A-Za-z0-9_-]{1,110}\Z')
PINNED_PUNCTUATION = MARKERS+'&【】'


def require(value, code, message):
    if not value:
        raise FormatError(code,message)


def parse_table(raw, name):
    require(name in TABLES and type(raw) is bytes and len(raw)<=LIMIT,'config','Expected a bounded Kunado UI table')
    try:
        text = raw.decode('utf-8-sig','strict')
    except UnicodeError as error:
        raise FormatError('encoding','Kunado UI tables require UTF-8') from error
    scan = Scanner(text)
    for token in ('@iscript',f'tf.{name}','=','%['):
        scan.token(token)
    fields = {}
    while True:
        scan.skip()
        if text[scan.pos:scan.pos+1]==']':
            break
        key,escaped,*_ = scan.quoted()
        require(not escaped and KEY.fullmatch(key) and key not in fields and len(fields)<400,
                'syntax','Invalid or duplicate Kunado UI key')
        scan.token('=>')
        value,escaped,start,end,delimiter = scan.quoted()
        fields[key] = {'value':value,'escaped':escaped,'start':start,'end':end,'delimiter':delimiter}
        scan.skip()
        if text[scan.pos:scan.pos+1]!=',':
            break
        scan.pos += 1
    for token in (']',';','@endscript','@return'):
        scan.token(token)
    scan.skip()
    require(scan.pos==len(text) and fields,'syntax','Only a single plain Kunado UI dictionary is supported')
    return text,fields


def visible(field):
    value = field['value']
    if field['escaped']:
        value = value.replace('\\n','\n')
        if '\\' in value:
            return None
    if not value.strip():
        return None
    return value if all(c in ALPHABET or unicodedata.category(c)[0] in 'LMN' for c in value) else None


def marks(text):
    return tuple(c for c in text if c in PINNED_PUNCTUATION)


def edges(value):
    return value[:len(value)-len(value.lstrip())],value[len(value.rstrip()):]


class DisplayTable:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @classmethod
    def validate_config(cls, config):
        allowed = (*TABLES, picker.TABLE) if cls is DisplayTable else TABLES
        require(isinstance(config,Mapping) and set(config)=={'table'}
                and type(config['table']) is str and config['table'] in allowed,
                'config','Select the exact Kunado UI table')

    def parse(self, raw, config):
        self.validate_config(config)
        if config['table'] == picker.TABLE:
            return picker.parse(raw, FORMAT)
        source,fields = parse_table(raw,config['table'])
        values = [(key,visible(field)) for key,field in fields.items()]
        items = [(key,text) for key,text in values if text is not None]
        return Document(FORMAT,raw,tuple(Unit(key,value,order=i) for i,(key,value) in enumerate(items)),
            (sha256(raw).digest(),source,tuple(fields)))

    def render(self, document, translations, config):
        self.validate_config(config)
        if config['table'] == picker.TABLE:
            return picker.render(document, translations, FORMAT)
        require(type(document) is Document and isinstance(translations,Mapping) and len(translations)<=400,
                'contract','Expected a Kunado UI dictionary snapshot and bounded translations')
        original = self.parse(document.raw,config)
        require(original==document,'snapshot','Kunado UI source snapshot changed')
        source,fields = parse_table(original.raw,config['table'])
        known = {item.key:item.source for item in original.units}
        changes = dict(translations)
        require(changes.keys()<=known.keys(),'unknown_key','Unknown Kunado UI key')
        if not changes:
            return original.raw
        result = []
        cursor = 0
        for key,field in fields.items():
            if key not in changes or changes[key]==known[key]:
                continue
            value = changes[key]
            delimiter = field['delimiter']
            require(type(value) is str and 0<len(value)<=12000 and delimiter not in value
                    and (config['table'] != '_nameLang' or len(value) <= 128 and value.isprintable())
                    and visible({'value':value,'escaped':False})==value and marks(value)==marks(known[key])
                    and edges(value)==edges(known[key]),
                    'unsafe_text','Keep the native display controls and literal delimiter')
            result.append(source[cursor:field['start']])
            result.append(value.replace('\n','\\n'))
            cursor = field['end']
        result.append(source[cursor:])
        bom = b'\xef\xbb\xbf' if original.raw.startswith(b'\xef\xbb\xbf') else b''
        raw = bom+''.join(result).encode('utf8')
        fresh = self.parse(raw,config)
        require(tuple((u.key,u.source) for u in fresh.units)==tuple((u.key,changes.get(u.key,u.source))
                    for u in original.units),'integrity','Kunado UI render changed a field outside the requested edits')
        return raw
