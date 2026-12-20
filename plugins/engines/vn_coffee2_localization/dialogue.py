"""Bounded Standard-to-Polish CSV variant. SPDX-License-Identifier: GPL-3.0-only

The field scanner is an independent implementation informed by local read-only
interoperability research. Control-token matching adapts the project's existing
GPL-3.0-only vn_unity_container CSV guard. No game implementation is included.
"""
from collections.abc import Mapping
from dataclasses import dataclass
import re

from scriptneko.sdk import Diagnostic, Document, FormatError, Unit

VARIANT='coffee2-dialogue-standard-to-polish-v1'
HEADERS=('Key','Description','Standard','Indonesian','Japanese','Chinese','Korean',
         'TraditionalChinese','Russian','German','French','Spanish','Brazil','Turkish','Polish')
MAX_BYTES=64*1024*1024
MAX_CELL=1000000
MAX_ROWS=100001
MAX_CELLS=250000
SPEAKER_KEY = re.compile(r'SAY\.[A-Za-z][A-Za-z0-9_]{0,63}\.[0-9]{1,16}\.([A-Za-z][A-Za-z0-9 _-]{0,63})')
TOKENS=re.compile(r"(?<![A-Za-z0-9_])[0-9]{1,16}%[!,](?=\s|$)|\r\n|[\r\n\t\v]|\\[nrtv\\]|\{\{|\}\}|\{[^{}\r\n]*\}|</?[A-Za-z][^<>\r\n]*>|\[[^\[\]\r\n]*\]|%[-+#0 ']*[A-Za-z0-9_$.*+#'-]+|%(?:\d+\$)?[-+#0 ]*(?:\d+|\*)?(?:\.(?:\d+|\*))?[hlL]?[diouxXeEfFgGcs%]|[{}\[\]<>%\\]")

def fail(code, message):
    raise FormatError(code,message)

def freeze(value, maximum):
    if not isinstance(value,Mapping): fail('mapping','A bounded mapping is required')
    out={}
    for key,item in value.items():
        if type(key) is not str or key in out or len(out)>=maximum:
            fail('mapping','Mapping keys must be unique bounded strings')
        out[key]=item
    return out

def valid_config(value,variant):
    value=freeze(value,4)
    if set(value)!={'variant'} or type(value['variant']) is not str or value['variant']!=variant:
        fail('config','Select the explicit Coffee Talk 2 CSV variant')

def opaque_percent(value):
    return any(m.group().startswith('%') and m.end()<len(value)
               and (m.group()=='%' or value[m.end()] in '([{<') for m in TOKENS.finditer(value))

@dataclass(frozen=True)
class Cell:
    start:int
    end:int
    value:str

@dataclass(frozen=True)
class Selected:
    key:str
    target:Cell

@dataclass(frozen=True)
class Snapshot:
    text:str
    bom:bytes
    selected:tuple

def read_rows(text, *, normalize_quoted_lf=True, allow_record_crlf=True):
    rows=[]; row=[]; i=0; count_cells=0
    while i<len(text):
        if count_cells>=MAX_CELLS:fail('limit','CSV contains too many fields')
        start=i
        if text[i]=='"':
            i+=1; chars=[]; segment=i; count=0
            while True:
                if i>=len(text): fail('csv','Unterminated quoted CSV field')
                ch=text[i]
                if ch=='"':
                    if i+1<len(text) and text[i+1]=='"': chars.append('"');i+=2;count+=1;continue
                    i+=1;break
                if ch=='\r' and text[i:i+2]=='\r\n': chars.append('\r\n');i+=2;count+=2
                elif ch=='\n': chars.append('\r\n' if normalize_quoted_lf else '\n');i+=1;count+=2 if normalize_quoted_lf else 1
                else: chars.append(ch);i+=1;count+=1
                if count>MAX_CELL: fail('limit','CSV cell is too large')
            value=''.join(chars)
            if i<len(text) and text[i] not in ',\r\n': fail('csv','Ambiguous bytes after quoted CSV field')
            if i<len(text) and text[i]=='\r' and text[i:i+2]!='\r\n': fail('csv','Ambiguous CR after quoted CSV field')
        else:
            while i<len(text) and text[i]!=',' and text[i]!='\n' and text[i:i+2]!='\r\n':
                if text[i]=='"': fail('csv','Unqualified quote in unquoted CSV field')
                i+=1
                if i-start>MAX_CELL: fail('limit','CSV cell is too large')
            value=text[start:i]
        row.append(Cell(start,i,value));count_cells+=1
        if len(row)>64: fail('limit','CSV row has too many columns')
        if i<len(text) and text[i]==',':
            i+=1
            if i==len(text):
                if count_cells>=MAX_CELLS:fail('limit','CSV contains too many fields')
                row.append(Cell(i,i,''));count_cells+=1
            else: continue
        elif text[i:i+2]=='\r\n':
            if not allow_record_crlf: fail('csv','Unqualified CRLF UI record delimiter')
            i+=2
        elif text[i:i+1]=='\n': i+=1
        rows.append(tuple(row));row=[]
        if len(rows)>MAX_ROWS: fail('limit','CSV has too many rows')
    return tuple(rows)

class CoffeeDialogueCsv:
    api_version=1
    version='0.1.0'
    format_id='vn_coffee2_localization:standard-to-polish'
    variant=VARIANT
    headers=HEADERS
    source_index=2
    target_index=14
    normalize_quoted_lf=True
    allow_record_crlf=True
    has_spoken_keys = True

    def validate_config(self, config):
        valid_config(config,self.variant)

    def parse(self, raw, config):
        valid_config(config,self.variant)
        if type(raw) is not bytes or not 0<len(raw)<=MAX_BYTES: fail('limit','CSV requires bounded immutable bytes')
        bom=b'\xef\xbb\xbf' if raw.startswith(b'\xef\xbb\xbf') else b''
        try: text=raw[len(bom):].decode('utf-8','strict')
        except UnicodeError as e: raise FormatError('encoding','CSV requires strict UTF-8') from e
        if '\ufeff' in text or any(ord(ch)<32 and ch not in '\r\n\t' for ch in text):
            fail('encoding','Unknown binary control or embedded BOM')
        rows=read_rows(text,normalize_quoted_lf=self.normalize_quoted_lf,allow_record_crlf=self.allow_record_crlf)
        if not rows or tuple(c.value for c in rows[0])!=self.headers: fail('schema','CSV header differs from the pinned schema')
        units=[];selected=[];diagnostics=[];keys=set()
        for number,row in enumerate(rows[1:],2):
            if len(row)!=len(self.headers): fail('csv','CSV row differs from the pinned schema')
            native_key,source,target=row[0].value,row[self.source_index].value,row[self.target_index]
            if native_key:
                if native_key in keys: fail('duplicate_key','CSV contains a duplicate native key')
                keys.add(native_key)
            if not native_key or not source: continue
            key=f'row-{number:06d}'
            if opaque_percent(source):
                diagnostics.append(Diagnostic('opaque_percent_template','Unqualified percent token retained without an editable unit',key,'info'))
                continue
            speaker = SPEAKER_KEY.fullmatch(native_key) if self.has_spoken_keys else None
            units.append(Unit(key, source, target=target.value,
                              speaker=speaker[1] if speaker else None, order=len(units)))
            selected.append(Selected(key,target))
        return Document(self.format_id,raw,tuple(units),Snapshot(text,bom,tuple(selected)),tuple(diagnostics))

    def render(self, document, translations, config):
        valid_config(config,self.variant)
        changes=freeze(translations,100000)
        if type(document) is not Document: fail('snapshot','Expected the original CSV snapshot')
        baseline=self.parse(document.raw,config)
        if (document!=baseline or type(document.state) is not Snapshot or document.state!=baseline.state):
            fail('snapshot','CSV snapshot was modified')
        known={u.key:u for u in baseline.units}
        if any(key not in known for key in changes): fail('unknown_key','Unknown CSV unit')
        total=0
        for key,value in changes.items():
            if type(value) is not str or len(value)>MAX_CELL: fail('literal','Translation must be bounded text')
            try: total+=len(value.encode('utf-8','strict'))
            except UnicodeError as e: raise FormatError('literal','Invalid Unicode translation') from e
            if total>MAX_BYTES: fail('limit','Translations exceed the byte budget')
            if '\ufeff' in value or any(ord(ch)<32 and ch not in '\r\n\t' for ch in value):
                fail('literal','Unknown binary control in translation')
            if opaque_percent(value) or TOKENS.findall(value)!=TOKENS.findall(known[key].source):
                fail('controls','Translation must preserve source control tokens')
        parts=[];cursor=0
        for selected in baseline.state.selected:
            cell=selected.target;parts.append(baseline.state.text[cursor:cell.start])
            if selected.key not in changes or changes[selected.key]==cell.value:
                parts.append(baseline.state.text[cell.start:cell.end])
            else:
                value=changes[selected.key]
                parts.append('"'+value.replace('"','""')+'"' if any(ch in value for ch in ',"\r\n') else value)
            cursor=cell.end
        parts.append(baseline.state.text[cursor:])
        output=baseline.state.bom+''.join(parts).encode('utf-8')
        if len(output)>MAX_BYTES: fail('limit','Edited CSV exceeds the byte budget')
        checked=self.parse(output,config)
        expected=[(u.key,u.source,changes.get(u.key,u.target),u.speaker) for u in baseline.units]
        if [(u.key,u.source,u.target,u.speaker) for u in checked.units]!=expected:
            fail('csv','CSV edit changed the selected field projection')
        return output


class CoffeeOriginalDialogueCsv(CoffeeDialogueCsv):
    format_id = 'vn_coffee2_localization:coffee-original-standard-to-polish'
    variant = 'coffee-original-dialogue-standard-to-polish-v1'
    headers = ('Key', 'Description', 'Standard', 'Japanese', 'Chinese', 'Korean',
               'TraditionalChinese', 'Russian', 'German', 'French', 'Indonesian',
               'Spanish', 'Brazil', 'Turkish', 'Polish')
