# SPDX-License-Identifier: GPL-3.0-only
"""Strict, independently implemented external %key% TAB value tables.

Game bytecode and resources are never interpreted. Source key order, line ends,
opaque punctuation and all unedited bytes are retained. Exact game profiles are
responsible for selecting qualified files and locale behavior.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re
import unicodedata

from scriptneko.sdk import Cancellation, Diagnostic, Document, FormatError, Unit

VARIANT='utf8-percent-key-tab-v1'
MAX_BYTES=16*1024**2
MAX_LINE=128*1024
MAX_UNITS=100000
ROW=re.compile(r'^%([A-Za-z0-9_.-]+)%\t([^\r\n]*)$')
LINES=re.compile(r'[^\r\n]*(?:\r\n|\r|\n|$)')

def fail(code,message):
    raise FormatError(code,message)

def literal(value):
    return all(not unicodedata.category(c).startswith('C') and c not in '\x85\u2028\u2029' for c in value)

def anchors(value):
    # Preserve whole potential tokens. Bare percent is admitted only after a
    # digit, bare @ only between whitespace. Dollar identifiers/numbers are
    # opaque tokens. Unrecognized scripting delimiters block edits entirely.
    result=[];i=0
    while i<len(value):
        c=value[i]
        if c=='%':
            token=re.match(r'%[A-Za-z_][A-Za-z0-9_.-]*%',value[i:])
            if token:
                result.append(token[0]);i+=len(token[0]);continue
            if i and value[i-1].isdigit():result.append('%');i+=1;continue
            return None
        if c=='[':
            end=value.find(']',i+1)
            if end<0 or '[' in value[i+1:end]:return None
            result.append(value[i:end+1]);i=end+1;continue
        if c==']':return None
        if c in '\\{}<>#¬&_+/':
            # Their complete meaning and token boundaries are not qualified.
            # Even ordinary-looking punctuation can introduce an argument.
            return None
        if c=='$':
            token=re.match(r'\$[A-Za-z0-9_]+',value[i:])
            if not token:return None
            result.append(token[0]);i+=len(token[0]);continue
        if c=='@':
            token=re.match(r'@[A-Za-z_][A-Za-z0-9_]*',value[i:])
            if token:
                result.append(token[0]);i+=len(token[0]);continue
            if i and i+1<len(value) and value[i-1].isspace() and value[i+1].isspace():
                result.append('@');i+=1;continue
            return None
        i+=1
    return tuple(result)

@dataclass(frozen=True)
class State:
    digest:bytes
    text:str
    spans:tuple

class LocalizedTable:
    api_version=1
    format_id='vn_gamemaker_red_strings:percent-table'
    version='1.0.0'

    def __init__(self,cancellation=None):
        self.cancellation=cancellation or Cancellation()

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!={'variant':VARIANT}:
            fail('config','Select the explicit UTF-8 percent-key table variant')

    def parse(self,raw,config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw)>MAX_BYTES:
            fail('limit','Source exceeds the 16 MiB text budget')
        try:
            text=raw.decode('utf-8','strict')
        except UnicodeError as error:
            raise FormatError('encoding','Expected strict UTF-8') from error
        units=[]; spans=[]; known=set(); diagnostics=[]
        for line in LINES.finditer(text):
            if line.start()==line.end():continue
            self.cancellation.check()
            body=line[0].rstrip('\r\n')
            if len(body.encode('utf-8'))>MAX_LINE:
                fail('limit','Text line exceeds the byte budget')
            if not body.strip(' \t'):continue
            match=ROW.fullmatch(body)
            if match is None or not literal(match[2]):
                fail('structure','Unsupported table row or control character')
            key,value=match.groups()
            if key in known:fail('structure','Duplicate table key')
            known.add(key)
            if len(known)>MAX_UNITS:fail('limit','Too many table entries')
            if anchors(value) is None:
                diagnostics.append(Diagnostic('opaque_marker','Unknown marker syntax: this entry is retained without an editable unit',key,'warning'))
                continue
            units.append(Unit(key=key,source=value,order=len(units)))
            spans.append((key,line.start()+match.start(2),line.start()+match.end(2)))
        if not known:fail('structure','Empty localization table')
        return Document(self.format_id,raw,tuple(units),State(sha256(raw).digest(),text,tuple(spans)),tuple(diagnostics))

    def render(self,document,translations,config):
        if type(document) is not Document or type(document.raw) is not bytes:
            fail('snapshot','Expected parsed localization table')
        checked=self.parse(document.raw,config)
        if (document.format_id!=self.format_id or document.api_version!=1 or type(document.state) is not State
            or document.state!=checked.state or document.units!=checked.units or document.diagnostics!=checked.diagnostics):
            fail('snapshot','Document differs from its canonical source')
        known={unit.key:unit.source for unit in checked.units}
        if not isinstance(translations,Mapping) or any(type(k) is not str or k not in known for k in translations):
            fail('unknown_key','Unknown localization table key')
        patches=[];projected=len(document.raw)
        for key,start,end in checked.state.spans:
            self.cancellation.check()
            target=translations.get(key,known[key])
            native=known[key]
            if type(target) is not str or not literal(target):
                fail('control','Target changes reserved punctuation or introduces a control character')
            if target!=native and (anchors(native) is None or anchors(target)!=anchors(native)):
                fail('control','Target changes a protected token or the source has unknown marker syntax')
            try:encoded=target.encode('utf-8','strict')
            except UnicodeError as error:raise FormatError('encoding','Invalid target text') from error
            if len(encoded)>MAX_LINE:fail('limit','Translated text exceeds the line budget')
            projected+=len(encoded)-len(known[key].encode('utf-8'))
            if projected>MAX_BYTES:fail('limit','Translated table exceeds the byte budget')
            if target!=known[key]:patches.append((start,end,target))
        if not patches:return document.raw
        parts=[];cursor=0
        for start,end,target in patches:
            parts.extend((checked.state.text[cursor:start],target));cursor=end
        parts.append(checked.state.text[cursor:])
        result=''.join(parts).encode('utf-8')
        reparsed=self.parse(result,config)
        expected=[(unit.key,translations.get(unit.key,unit.source)) for unit in checked.units]
        if [(unit.key,unit.source) for unit in reparsed.units]!=expected:
            fail('structure','Translated table changed its keys or row structure')
        return result
