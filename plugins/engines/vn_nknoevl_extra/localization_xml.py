# SPDX-License-Identifier: GPL-3.0-only
"""Bounded native NekoNovel system strings; no game code is interpreted."""
from dataclasses import dataclass
from collections.abc import Mapping
import re
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

from scriptneko.sdk import Document, FormatError, Unit

VARIANT = 'nekonovel-localizations-xml-utf8-v1'
TAG = re.compile(rb'<String Key="(?P<key>[A-Za-z][A-Za-z0-9]{0,63})">(?P<body>[^<]*)</String>')
TOKEN = re.compile(r'%[su]|\\n')
MAX_BYTES = 65536

@dataclass(frozen=True)
class State:
    spans: tuple
    keys: tuple

class NKLocalizationXML:
    api_version = 1
    format_id = 'vn_nknoevl_extra:localizations-xml'
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant':VARIANT}:
            raise FormatError('config','Expected exact NekoNovel XML variant')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
            raise FormatError('limit','System localization XML exceeds its byte budget')
        if b'<!DOCTYPE' in raw or b'<!ENTITY' in raw:
            raise FormatError('xml','Localization XML must not declare document types or entities')
        try:
            root = ET.fromstring(raw)
        except ET.ParseError as error:
            raise FormatError('xml','System localization XML is malformed') from error
        if root.tag != 'NekoNovel_Localizations' or root.attrib or len(root) != 15:
            raise FormatError('variant','Unexpected localization root or entry count')
        found = list(TAG.finditer(raw))
        if len(found) != 15:
            raise FormatError('variant','Localization values need literal String elements')
        entries = []
        spans = []
        keys = []
        for ordinal,(element,match) in enumerate(zip(root,found,strict=True)):
            key = match['key'].decode('ascii')
            if (element.tag != 'String' or element.attrib != {'Key':key}
                    or len(element) or not isinstance(element.text,str)):
                raise FormatError('variant','Unexpected localization element')
            if key in keys or any(ord(ch)<32 and ch not in '\t' for ch in element.text):
                raise FormatError('variant','Duplicate key or XML control character')
            keys.append(key)
            if key == 'SystemDefaultFont':
                continue
            entries.append(Unit(key,element.text,order=len(entries)))
            spans.append((key,*match.span('body')))
        if keys[0] != 'SystemDefaultFont' or len(entries) != 14:
            raise FormatError('variant','Expected one font field and fourteen system strings')
        return Document(self.format_id,raw,tuple(entries),State(tuple(spans),tuple(keys)))

    def render(self, document, replacements, config):
        self.validate_config(config)
        if not isinstance(document,Document) or not isinstance(replacements,Mapping):
            raise FormatError('contract','Expected source document and replacement map')
        baseline = self.parse(document.raw,config)
        if document != baseline:
            raise FormatError('snapshot','System localization snapshot differs')
        source = {unit.key:unit.source for unit in baseline.units}
        if set(replacements)-set(source):
            raise FormatError('key','Unknown localization key')
        changes = []
        for key,start,stop in baseline.state.spans:
            target = replacements.get(key,source[key])
            if type(target) is not str or not target or len(target)>8192 or target != target.strip(' \t'):
                raise FormatError('text','Replacement is not bounded plain text')
            if (any(ord(ch)<32 or ch in '\x7f\x85\u2028\u2029' for ch in target)
                    or TOKEN.findall(target) != TOKEN.findall(source[key])):
                raise FormatError('text','Localization controls or placeholders changed')
            if '%' in TOKEN.sub('', target) or '\\' in TOKEN.sub('', target):
                raise FormatError('text','Localization target contains an unqualified format or escape sequence')
            if target != source[key]:
                changes.append((start,stop,escape(target).encode('utf8')))
        if not changes:
            return baseline.raw
        output = bytearray(baseline.raw)
        for start,stop,value in reversed(changes):
            output[start:stop] = value
        output = bytes(output)
        fresh = self.parse(output,config)
        if [(u.key,u.source) for u in fresh.units] != [(u.key,replacements.get(u.key,u.source)) for u in baseline.units]:
            raise FormatError('verify','Fresh XML readback differs')
        return output
