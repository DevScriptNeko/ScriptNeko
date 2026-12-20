# SPDX-License-Identifier: GPL-3.0-only
"""English spans in the shipping Windows Dialogue_LOC.csv, including its nonstandard quoting."""
from collections.abc import Mapping
from hashlib import sha256
import re
from scriptneko.sdk import Document, Unit, FormatError

CONFIG={'variant':'sfl-english-outer-csv-v1'}
HEADER='"Translation ID;""Speaker"";""en-US"";""cn-CN"";non-US2"";""Comment""",,,,,,,,,,'
ROW=re.compile(r'^"(?P<ident>[^;\r\n]+); *""(?P<speaker>[^";\r\n]+)"" *; *(?P<open>""|)(?P<text>.*?)(?P<close>""|) *; *""(?P<zh>.*?)(?:"" *)?;",{10} *$',re.S)
CONTROLS=re.compile(r'\[pause=(?:\.2|\.5|\.05)\]|LNBRK|\n')
SHAPE='0f114c471d01a09cc7cd740e62266c2a634d9ab5fcf357c99d171b24fa52fca1'

def check(ok,message):
    if not ok: raise FormatError('sfl',message)

def visible(s):
    check(type(s) is str and 0<len(s)<=4096 and s.strip(),'Empty or overlong caption')
    bare=CONTROLS.sub('',s)
    check(all(ch.isprintable() and ch not in ';[]\\{}#%$|^@<>' for ch in bare),'Unexpected control or separator')

class Dialogue:
    api_version=1
    version='1.0.0'
    format_id='vn_sfl:english'
    def validate_config(self,config):
        check(isinstance(config,Mapping) and dict(config)==CONFIG,'Choose the shipping English CSV variant')
    def parse(self,raw,config):
        self.validate_config(config)
        check(type(raw) is bytes and len(raw)<=8*1024*1024 and raw.startswith(b'\xef\xbb\xbf'),'Expected a bounded UTF-8 BOM CSV')
        try: text=raw[3:].decode('utf8')
        except UnicodeError as exc:raise FormatError('encoding','Invalid UTF-8') from exc
        lines=text.split('\r\n')
        check(lines[0]==HEADER and len(lines)==2208,'Wrong table header or line count')
        units=[]; spans=[]; structure=[HEADER]
        offset=len(HEADER)+2
        for line_no,row in enumerate(lines[1:],1):
            if row in ('',','*10):
                structure.append(row)
            else:
                check(len(row)<=16000,'Unbounded CSV record')
                m=ROW.fullmatch(row)
                check(m is not None,'Malformed native CSV record')
                a,b=m.span('text')
                # Two English verses end in a literal semicolon before the doubled quote.
                if line_no in (1704,1716):
                    check(row[b:b+6]==';"";""','Missing verse punctuation')
                source=m['text'].replace('""','"')
                check(source.replace('"','""')==m['text'],'Unpaired outer quote')
                visible(source)
                key=f'row-{line_no:04d}'
                speaker=None if m['speaker']=='NONE' else m['speaker']
                units.append(Unit(key,source,speaker=speaker,order=len(units)))
                spans.append((offset+a,offset+b))
                structure.append(row[:a]+'\x00'.join(CONTROLS.findall(source))+row[b:])
            offset+=len(row)+2
        check(len(units)==2187 and sha256('\r\n'.join(structure).encode()).hexdigest()==SHAPE,'Unexpected table structure or locked fields')
        return Document(self.format_id,raw,tuple(units),tuple(spans))
    def render(self,document,translations,config):
        check(type(document) is Document and isinstance(translations,Mapping),'Expected document and keyed translations')
        doc=self.parse(document.raw,config)
        check(doc==document and set(translations)<=set(u.key for u in doc.units),'Unknown field or stale snapshot')
        plain=doc.raw[3:].decode('utf8')
        parts=[]; expected=[]; pos=0
        for (a,b),unit in zip(doc.state,doc.units):
            value=translations.get(unit.key,unit.source)
            visible(value)
            check(CONTROLS.findall(value)==CONTROLS.findall(unit.source),'Retain exact native pause and break tokens in order')
            parts.extend((plain[pos:a],value.replace('"','""')))
            expected.append(value)
            pos=b
        parts.append(plain[pos:])
        out=b'\xef\xbb\xbf'+''.join(parts).encode('utf8')
        check([u.source for u in self.parse(out,config).units]==expected,'Replacement does not round-trip as one cell')
        return out
