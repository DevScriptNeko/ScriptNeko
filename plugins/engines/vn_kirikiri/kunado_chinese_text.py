# SPDX-License-Identifier: GPL-3.0-only
"""Detached, static Kunado Chinese dictionary and package admission candidate."""

from collections.abc import Mapping
from hashlib import sha256
import unicodedata

from scriptneko.sdk import Document, NativePackageContext, Unit, native_context_to_dict
from .kunado_dictionary import MAX_TEXT, PUNCTUATION, fail
from .kunado_display_tables import ALPHABET, TABLES, DisplayTable, parse_table
from .kunado_linked_package import LinkedNativeKunado
from .kunado_named_display import LinkedNativeDisplayNameDictionary
from .kunado_package import fail as package_fail
from .kunado_punctuation import MARKERS, PunctuationDictionary


LOCALES = {'zh-CN':'zhcn','zh-TW':'zhtw'}
CJK = '\u3002\uff0c\u300d\u300c\uff1f\u300e\u300f\u2015\uff01\u3001\u3000\u301c\uff1d'
CJK += '\uff08\uff09\uff5e\uff05\u30fb\uff1a\u02d9\uff0f\u00d7+'
UI_PUNCTUATION = '\uff1b*[]\u203b\uff65'
CONTROLS = MARKERS+'\uff1d\uff05\uff0f'


def decode_literal(value, escaped):
    if escaped:
        value = value.replace('\\n','\n')
    return None if '\\' in value else value


def qualify(value, allowed):
    return (type(value) is str and 0<len(value)<=MAX_TEXT and bool(value.strip())
            and all(c in allowed or unicodedata.category(c)[0] in 'LMN' for c in value))


def boundary(value):
    return (value[:len(value)-len(value.lstrip())],value[len(value.rstrip()):],
            tuple(c for c in value if c in CONTROLS))


def story_value(value):
    return qualify(value,PUNCTUATION+MARKERS+CJK) and all(
        index+1<len(value) and value[index+1]==' ' for index,char in enumerate(value) if char in '/%')


def interface_boundary(value):
    return boundary(value),tuple(char for char in value if char in '&【】*[]')


class ChineseStory(PunctuationDictionary):
    variant = 'stock-kunado-chinese-story-v1'

    def project_value(self, original, escaped):
        source = decode_literal(original,escaped)
        if story_value(source):
            return source
        return None

    def validate_target(self, value, source):
        if not story_value(value) or boundary(value)!=boundary(source):
            fail('unsafe_text','Preserve Kunado line breaks, stock controls and edge whitespace')


class LinkedChineseStory(LinkedNativeDisplayNameDictionary):
    format_id = 'vn_kirikiri:kunado-linked-chinese-story'
    variant = 'stock-kunado-linked-chinese-story-v1'
    dictionary_type = ChineseStory
    native_variant = ChineseStory.variant


def chinese_names(raw):
    _,fields = parse_table(raw,'_nameLang')
    names = {}
    for key,field in fields.items():
        value = decode_literal(field['value'],field['escaped'])
        if value is None or value and (not qualify(value,ALPHABET+CJK) or not value.isprintable()
                                       or len(value)>128 or value!=value.strip()):
            fail('names','Unexpected stock Chinese display label')
        names[key] = value
    return names


class ChineseDisplayTable(DisplayTable):
    format_id = 'vn_kirikiri:kunado-chinese-display-table'

    def parse(self, raw, config):
        self.validate_config(config)
        source,fields = parse_table(raw,config['table'])
        units = []
        for key,row in fields.items():
            value = decode_literal(row['value'],row['escaped'])
            if qualify(value,ALPHABET+CJK+UI_PUNCTUATION):
                units.append(Unit(key,value,order=len(units)))
        return Document(self.format_id,raw,tuple(units),(sha256(raw).digest(),source,tuple(fields)))

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations,Mapping) or len(translations)>400:
            fail('contract','Expected a bounded Chinese UI table snapshot')
        original = self.parse(document.raw,config)
        if original!=document:
            fail('snapshot','Chinese UI table changed before editing')
        source,fields = parse_table(original.raw,config['table'])
        known = {unit.key:unit.source for unit in original.units}
        changes = dict(translations)
        if not changes.keys()<=known.keys():
            fail('unknown_key','Unknown Chinese UI dictionary key')
        cursor = 0
        edited = []
        for key,field in fields.items():
            if key not in changes or changes[key]==known[key]:
                continue
            value = changes[key]
            if (not qualify(value,ALPHABET+CJK+UI_PUNCTUATION) or field['delimiter'] in value
                    or interface_boundary(value)!=interface_boundary(known[key])):
                fail('unsafe_text','Preserve Chinese UI controls, whitespace and literal delimiter')
            edited.extend((source[cursor:field['start']],value.replace('\n','\\n')))
            cursor = field['end']
        if not edited:
            return original.raw
        edited.append(source[cursor:])
        bom = b'\xef\xbb\xbf' if original.raw.startswith(b'\xef\xbb\xbf') else b''
        raw = bom+''.join(edited).encode('utf-8')
        fresh = self.parse(raw,config)
        if [(unit.key,unit.source) for unit in fresh.units]!=[(key,changes.get(key,old)) for key,old in known.items()]:
            fail('integrity','A Chinese UI field changed outside the selected translation')
        return raw


class ChineseNativePackage(LinkedNativeKunado):
    dictionary_type = ChineseStory
    text_config = {'variant':ChineseStory.variant}
    language = None

    @classmethod
    def validate_context(cls, config, *, context):
        cls.config(config)
        if type(context) is not NativePackageContext or native_context_to_dict(context)['source_locale']!=cls.language:
            package_fail('context','Select the exact stock Chinese locale')

    def text_format(self, name):
        base = f'lang/lang_{LOCALES[self.language]}/'
        if not name.startswith(base):
            return None
        member = name.removeprefix(base)
        if member.endswith('_lang.tjs') and '/' not in member:
            return self.text,self.text_config
        table = member.removesuffix('.ks')
        if member.endswith('.ks') and table in TABLES:
            return ChineseDisplayTable(),{'table':table}
        return None


class SimplifiedChineseNativePackage(ChineseNativePackage):
    language = 'zh-CN'


class TraditionalChineseNativePackage(ChineseNativePackage):
    language = 'zh-TW'
