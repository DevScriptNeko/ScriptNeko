# SPDX-License-Identifier: GPL-3.0-only
"""Verified native display slots in the exact Sucker for Love STRG table."""
import struct,re,json
from hashlib import sha256
from collections.abc import Mapping
from scriptneko.sdk import Document, Unit, FormatError

BASE=46953736
SIZE=666232
SCFG={'variant':'sfl-77-native-strings-v1'}
SELECTED=(4116,4118,4143,4186,4224,4252,4344,4354,4403,4404,4498,4506,4515,4530,
          4542,4611,4762,4763,4764,5202,5203,5204,*range(5483,5531),5714,6014,
          6156,6157,6244,6442,6449)
GROUPS={
  'DarlingName':(5491,5493,5495,5497,5499,5501,5503,5505,5507,5510,5512,5514,5517,5519,5521,5524,5529),
  'EstirName':(5202,5203,5204),
  'LnetaName':(5483,5487,5492,5494,5496,5498,5500,5502,5504,5506,5508,5511,5513,5515,5518,5520,5522,5523,5525,5526,5530,6156,6157),
  'MissyName':(4403,4404),
  'NyanlathotepName':(4762,4763,4764),
}
SOURCE_NAMES={'EstirName':'Estir','DarlingName':'Darling','LnetaName':"Ln'eta",'MissyName':'Missy','NyanlathotepName':'Nyanlathotep'}
SPEAKERS={n:key for key,numbers in GROUPS.items() for n in numbers}
BASELINE='3af91d5ceecd49709a38ed5fce6d2852ed93f7dc9a7f75cbf184ee7229b69aed'
LOCK='b275725851b79ea40a9b99e04207131e2998179df3dec5a443de1f9234ad5359'
CONTROL=re.compile(r'\[[^\]\[\r\n]{1,70}\]|\n')
def check(ok,why):
    if not ok:raise FormatError('sfl_display',why)

def text_bytes(value):
    check(type(value) is str and 0<len(value)<=2048 and value.strip(),'Expected nonempty display text')
    check(all(ch.isprintable() and ch not in '[]<>#$%{}\\|' for ch in CONTROL.sub('',value)),'Unsupported control or escape')
    return value.encode('utf8')

class Display:
    api_version=1
    version='1.0.0'
    format_id='vn_sfl:display'
    def validate_config(self,config):
        check(isinstance(config,Mapping) and set(config)=={'variant','source_names'} and config['variant']==SCFG['variant'],'Choose native display variant')
        labels=config['source_names']
        check(isinstance(labels,Mapping) and set(labels)==set(GROUPS) and
              all(type(v) is str and v.isprintable() and 0<len(v)<32 for v in labels.values()),'Invalid speaker labels')
        check(sha256(json.dumps(dict(labels),sort_keys=True).encode()).hexdigest()=='52833bb36da75fd3e674c0ea6ee43decc53546eb04069d7cbe911b3fddec5d02','Wrong source name table')

    def parse(self,raw,config):
        self.validate_config(config)
        check(type(raw) is bytes and len(raw)==SIZE and struct.unpack_from('<I',raw)[0]==13508,'Expected the reviewed STRG layout')
        masked=bytearray(raw)
        units=[];bounds=[];controls=[]
        for n in SELECTED:
            start,end=struct.unpack_from('<II',raw,4+4*n)
            start-=BASE;end-=BASE
            check(0<=start<end<=len(raw) and 6<=end-start<=4096,'Invalid display slot')
            size=struct.unpack_from('<I',raw,start)[0]
            check(0<size<=end-start-5 and not any(raw[start+4+size:end]),'Unexpected string terminator or padding')
            try:text=raw[start+4:start+4+size].decode('utf8')
            except UnicodeError as exc:raise FormatError('encoding','Invalid native UTF-8') from exc
            text_bytes(text)
            masked[start:end]=bytes(end-start)
            controls.append(CONTROL.findall(text))
            key=f'strg-{n:05d}-max{end-start-5}'
            units.append(Unit(key,text,speaker=config['source_names'].get(SPEAKERS.get(n)),order=len(units)))
            bounds.append((start,end))
        check(sha256(masked).hexdigest()==BASELINE and sha256(json.dumps(controls).encode()).hexdigest()==LOCK,'Changed locked STRG data, pause or formatting')
        return Document(self.format_id,raw,tuple(units),tuple(bounds))

    def render(self,document,translations,config):
        check(type(document) is Document and isinstance(translations,Mapping),'Expected native string document')
        doc=self.parse(document.raw,config)
        check(doc==document and set(translations)<={u.key for u in doc.units},'Invalid snapshot or translation key')
        out=bytearray(doc.raw)
        for u,(start,end) in zip(doc.units,doc.state):
            value=translations.get(u.key,u.source)
            if value==u.source:continue
            data=text_bytes(value)
            check(len(data)<=end-start-5,f'{u.key} exceeds the {end-start-5}-byte UTF-8 slot')
            out[start:end]=struct.pack('<I',len(data))+data+bytes(end-start-4-len(data))
        rebuilt=self.parse(bytes(out),config)
        check(all(u.source==translations.get(u.key,u.source) for u in rebuilt.units),'Native string write changed text')
        return rebuilt.raw
