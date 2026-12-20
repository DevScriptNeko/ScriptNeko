# SPDX-License-Identifier: GPL-3.0-only
"""Bounded SDK text adapter for exact fixed-width Win32 resource captions."""

from collections.abc import Mapping
from hashlib import sha256
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit


from .window_caption_roster import ROSTER
CONFIG = {'variant':'exhibit-w-happiness-language-en-win32-literal-captions-v1'}


class WindowCaptionCodec:
    api_version = 1
    format_id = 'vn_exhibit_clear:windows-resource-captions'
    version = '1.0.0'

    def validate_config(self, config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise FormatError('config','Choose the exact English ExHIBIT language resource')

    def parse(self, raw, config):
        self.validate_config(config)
        roster = ROSTER
        if type(raw) is not bytes or len(raw)!=roster['size']:
            raise FormatError('integrity','The language resource size differs')
        masked = bytearray(raw)
        fields = []
        units = []
        cursor = 0
        for row in roster['fields']:
            name,start,end = row['key'],row['offset'],row['end']
            if not cursor<=start<end<=len(raw) or (end-start)%2:
                raise FormatError('integrity','Invalid caption layout',name)
            text = decode_caption(raw[start:end],name)
            fields.append((name,start,end))
            units.append(Unit(name,text,order=len(units)))
            masked[start:end] = bytes(end-start)
            cursor = end
        if sha256(masked).hexdigest()!=roster['protected_bytes_sha256']:
            raise FormatError('integrity','Bytes outside the qualified English captions changed')
        return Document(self.format_id,raw,tuple(units),tuple(fields))

    def render(self, document, translations, config):
        if not isinstance(document,Document) or not isinstance(translations,Mapping):
            raise FormatError('contract','Expected a native caption snapshot')
        original = self.parse(document.raw,config)
        if original!=document or original.state!=document.state:
            raise FormatError('snapshot','The caption snapshot changed')
        if set(translations)-{unit.key for unit in original.units}:
            raise FormatError('key','Unrecognized caption key')
        result = bytearray(original.raw)
        expected = {}
        for unit, (name,start,end) in zip(original.units,original.state,strict=True):
            text = translations.get(name,unit.source)
            if not isinstance(text,str):
                raise FormatError('text','Expected a caption string',name)
            try:
                encoded = text.encode('utf-16-le','strict')
            except UnicodeError as error:
                raise FormatError('encoding','Caption contains invalid Unicode',name) from error
            if len(encoded)!=end-start:
                raise FormatError('size','Caption must preserve its UTF-16 byte length',name)
            decode_caption(encoded,name)
            result[start:end] = encoded
            expected[name] = text
        reopened = self.parse(bytes(result),config)
        if {unit.key:unit.source for unit in reopened.units}!=expected:
            raise FormatError('projection','Caption changed during native reopening')
        return reopened.raw


def decode_caption(data, key):
    try:
        text = data.decode('utf-16-le','strict')
    except UnicodeError as error:
        raise FormatError('encoding','Caption is not valid UTF-16',key) from error
    if not text or any(character in '%&' or unicodedata.category(character)[0]=='C' for character in text):
        raise FormatError('literal','Caption introduces markup, a shortcut marker, or a control character',key)
    return text
