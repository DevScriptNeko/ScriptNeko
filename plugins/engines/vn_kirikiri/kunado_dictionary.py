# SPDX-License-Identifier: GPL-3.0-only
"""One exact TJS dictionary shape as inert data; this is not a TJS evaluator."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re
import unicodedata

from scriptneko.sdk import Document,FormatError,Unit

ID='vn_kirikiri:kunado-dictionary'
VARIANT='static-en-dictionary-v1'
MAX_BYTES=16*1024*1024
MAX_ROWS=100000
MAX_TEXT=100000
PUNCTUATION=" .,!?;:'\"()\u2018\u2019\u201c\u201d\u2013\u2014\u2026\u00a1\u00bf-"

def fail(code,message):raise FormatError(code,message)

def plain(value):
    return (type(value) is str and 0<len(value)<=MAX_TEXT and value==value.strip()
            and all(c in PUNCTUATION or unicodedata.category(c)[0] in ('L','M','N') for c in value))

class Scanner:
    def __init__(self,text):self.text=text;self.pos=0
    def skip(self):
        text=self.text;n=len(text);i=self.pos
        while i<n:
            if text[i].isspace():i+=1;continue
            if text.startswith('//',i):
                end=text.find('\n',i+2);i=n if end<0 else end+1;continue
            if text.startswith('/*',i):
                end=text.find('*/',i+2)
                if end<0 or 0<=text.find('/*',i+2,end):fail('syntax','Unsupported block comment')
                i=end+2;continue
            break
        self.pos=i
    def token(self,token):
        self.skip()
        if not self.text.startswith(token,self.pos):fail('syntax','Unexpected dictionary syntax')
        self.pos+=len(token)
    def quoted(self):
        self.skip();t=self.text;i=self.pos
        if i>=len(t) or t[i] not in ('"',"'"):fail('syntax','Expected an ordinary quoted literal')
        quote=t[i];start=i+1;i=start;escaped=False
        while i<len(t):
            c=t[i]
            if c=='\\':
                if i+1>=len(t) or t[i+1] in '\r\n':fail('syntax','Invalid literal escape')
                escaped=True;i+=2;continue
            if c==quote:
                value=t[start:i];self.pos=i+1
                return value,escaped,start,i,quote
            if c in '\r\n' or c=='\0':fail('syntax','Literal is not a bounded single line')
            i+=1
        fail('syntax','Unterminated literal')

@dataclass(frozen=True,slots=True)
class Snapshot:
    digest:bytes
    config:tuple
    bom:bytes
    text:str
    spans:tuple

class StaticDictionary:
    api_version=1
    format_id=ID
    version='1.0.0'
    variant=VARIANT
    @classmethod
    def _config(cls,config):
        if not isinstance(config,Mapping):fail('config','A bounded dictionary config is required')
        try:
            if len(config)!=1:fail('config','Select the exact restricted TJS dictionary format')
            captured={}
            for key in config:
                if type(key) is not str or key!='variant' or key in captured:fail('config','Invalid config key')
                value=config[key]
                if type(value) is not str or value!=cls.variant:fail('config','Invalid dictionary variant')
                captured[key]=value
            if len(captured)!=1 or len(config)!=1:fail('config','Config changed during capture')
            return captured
        except (KeyError,TypeError,RuntimeError) as error:raise FormatError('config','Config changed during capture') from error
    @classmethod
    def validate_config(cls,config):
        cls._config(config)
    def project_value(self, original, escaped):
        return original if not escaped and plain(original) else None
    def project_row(self, scenario, key, original, escaped):
        return self.project_value(original, escaped)
    def validate_target(self, value, source):
        if not plain(value):
            fail('unsafe_text','Target contains unknown controls or edge whitespace')
    def encode_value(self, value, quote):
        if quote in value:
            fail('unsafe_text','Target contains this literal delimiter')
        return value
    def parse(self,raw,config):
        captured=self._config(config)
        if type(raw) is not bytes or len(raw)>MAX_BYTES:fail('limit','Dictionary exceeds its source byte limit')
        bom=b'\xef\xbb\xbf' if raw.startswith(b'\xef\xbb\xbf') else b''
        try:text=raw[len(bom):].decode('utf8','strict')
        except UnicodeError as error:raise FormatError('encoding','Expected UTF-8 dictionary') from error
        scan=Scanner(text);scan.token('tf.nowMessageLang');scan.token('=')
        name,escaped,_,_,_=scan.quoted()
        if escaped or not re.fullmatch(r'[A-Za-z0-9_-]{1,32}',name):fail('syntax','Invalid scenario identifier')
        scan.token(';');scan.token('tf.langScenario');scan.token('=');scan.token('%[')
        rows=0;keys=set();spans=[];units=[]
        while True:
            scan.skip()
            if text[scan.pos:scan.pos+1]==']':scan.pos+=1;break
            key,escaped,_,_,_=scan.quoted()
            if escaped or not key or not key.isascii() or key in keys:fail('syntax','Unsupported or duplicate dictionary key')
            keys.add(key);scan.token('=>');original,escaped,start,end,quote=scan.quoted()
            value=self.project_row(name,key,original,escaped)
            if value is not None:
                identity=f'pair-{rows:06d}'
                units.append(Unit(identity,value,order=len(units)))
                spans.append((identity,start,end,quote,original))
            rows+=1
            if rows>MAX_ROWS:fail('limit','Dictionary exceeds its row limit')
            scan.skip()
            if text[scan.pos:scan.pos+1]==',':scan.pos+=1;continue
            if text[scan.pos:scan.pos+1]==']':scan.pos+=1;break
            fail('syntax','Expected a dictionary separator')
        scan.token(';');scan.skip()
        if scan.pos!=len(text):fail('syntax','Additional executable statements are unsupported')
        if self._config(config)!=captured:fail('config','Config changed during parsing')
        return Document(self.format_id,raw,tuple(units),Snapshot(sha256(raw).digest(),tuple(sorted(captured.items())),bom,text,tuple(spans)))
    def render(self,document,translations,config):
        self.validate_config(config)
        if type(document) is not Document or type(document.raw) is not bytes:fail('snapshot','Expected parsed dictionary')
        checked=self.parse(document.raw,config)
        if (document.format_id!=self.format_id or document.api_version!=1 or type(document.state) is not Snapshot
                or document.state!=checked.state or document.units!=checked.units or document.diagnostics!=checked.diagnostics):
            fail('snapshot','Dictionary source snapshot differs')
        if not isinstance(translations,Mapping):fail('contract','Translations must be a mapping')
        known={unit.key:unit.source for unit in checked.units};captured={};size=0
        try:
            for key in translations:
                if type(key) is not str or key not in known or key in captured or len(captured)>=len(known):
                    fail('unknown_key','Unknown or duplicated dictionary key')
                value=translations[key]
                self.validate_target(value,known[key])
                size+=len(value)
                if size>MAX_BYTES:fail('limit','Translations exceed the aggregate limit')
                captured[key]=value
            if len(translations)!=len(captured):fail('contract','Translation mapping changed during capture')
        except (KeyError,TypeError,RuntimeError) as error:raise FormatError('contract','Translation mapping changed') from error
        # A hostile mapping can mutate a caller-owned snapshot during capture.
        fresh=self.parse(document.raw,config)
        if (document.state!=fresh.state or document.units!=fresh.units or document.diagnostics!=fresh.diagnostics):
            fail('snapshot','Dictionary snapshot changed during capture')
        if not captured:return document.raw
        pieces=[];position=0
        for key,start,end,quote,original in fresh.state.spans:
            value=original if key not in captured or captured[key]==known[key] else self.encode_value(captured[key],quote)
            pieces.append(fresh.state.text[position:start]);pieces.append(value);position=end
        pieces.append(fresh.state.text[position:])
        result=fresh.state.bom+''.join(pieces).encode('utf8','strict')
        if len(result)>MAX_BYTES:fail('limit','Rendered dictionary exceeds the byte limit')
        verified=self.parse(result,config)
        if (tuple(u.key for u in verified.units)!=tuple(u.key for u in fresh.units)
                or any(u.source!=captured.get(u.key,v.source) for u,v in zip(verified.units,fresh.units,strict=True))):
            fail('integrity','Rendered dictionary did not preserve selected unit identities')
        return result
