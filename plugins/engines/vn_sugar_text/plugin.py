# SPDX-License-Identifier: GPL-3.0-only
"""Sugar*Style, exact reviewed English V1 controls and static choices."""
from dataclasses import dataclass,replace
from collections.abc import Mapping
from hashlib import sha256
from struct import pack_into,unpack_from
import re
from scriptneko.sdk import Document,Unit
from plugins.vn_bgi import dsc
from plugins.vn_bgi.archive import _canonical_equal
from plugins.vn_bgi.scenario import fail,_literal,MAX_BYTES,MAX_TEXT,BgiScenario,MAX_SPEAKER_CHARACTERS
from plugins.vn_bgi.literal_runs import BgiLiteralRuns,Run,VARIANT
from plugins.vn_bgi.making_choice import MakingChoiceCodec,SPACE
from .pins import PINS

FRAGMENTS=re.compile(r'</?[iIbB]>|\n|\[|\]|&|[0-9]+%')

class Runs(BgiLiteralRuns):
    def parse(self,raw,config):
        source=super().parse(raw,config)
        # Exact native group roles are contextual metadata. Keep the two
        # names and their ampersand together, without interpreting a speaker.
        script=source.state.inner.state.script
        if b' & ' not in script:
            return source
        _,_,code,strings,targets=BgiScenario(self.cancellation).layout(script)
        groups={}
        for i,(off,op,_) in enumerate(code):
            if op!=0x140 or i<2 or code[i-2][1]!=3 or code[i-1][1]!=3:
                continue
            if off in targets or code[i-1][0] in targets:
                continue
            role=strings[code[i-2][2][0]][1].strip(SPACE)
            parts=role.split(' & ')
            if len(parts)==2 and len(role)<=MAX_SPEAKER_CHARACTERS and all(x and _literal(x) for x in parts):
                groups[f'{off:08x}']=role
        if not groups:
            return source
        units=tuple(replace(u,speaker=groups[u.key.split('-')[1]]) if not u.speaker and u.key.split('-')[1] in groups else u for u in source.units)
        return Document(source.format_id,raw,units,source.state)

    def parts(self,text,raw,relative,config):
        original=super().parts(text,raw,relative,config)
        if original:
            return original
        if text.encode('cp932')!=raw:
            return ()
        body=text.rstrip(' <')
        result=[]
        offset=0
        markers=list(FRAGMENTS.finditer(body))
        if not markers:
            return ()
        for start,end in [(m.start(),m.end()) for m in markers]+[(len(body),len(body))]:
            span=body[offset:start]
            core=span.strip(SPACE)
            if core:
                if not _literal(core):return ()
                pos=offset+len(span)-len(span.lstrip(SPACE))
                byte=len(body[:pos].encode('cp932'))
                key=f'message-{relative:08x}-control-{len(result):03d}'
                result.append((Run(key,byte,byte+len(core.encode('cp932'))),core))
            offset=end
        return tuple(result)

class Story(MakingChoiceCodec):
    format_id='vn_sugar_text:story'
    @staticmethod
    def base_codec(config,cancellation=None):
        return Runs(cancellation)

    @classmethod
    def validate_config(cls,config):
        if not isinstance(config,Mapping) or dict(config)!={'variant':VARIANT,'envelope':'dsc1'}:
            fail('config','Select the exact compressed Sugar Style English script')

@dataclass(frozen=True)
class Field:
    key:str
    operand:int
    left:bytes
    right:bytes

class Auxiliary:
    format_id='vn_sugar_text:auxiliary'
    api_version=1
    version='1.0.0'

    def validate_config(self,config):
        if not isinstance(config,Mapping) or set(config)!={'member'} or type(config['member']) is not str or config['member'] not in PINS:
            fail('config','Select an exact Sugar Style auxiliary member')

    def parse(self,raw,config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw)>MAX_BYTES:
            fail('limit','Expected bounded native DSC1')
        base,stock,checksum,rows=PINS[config['member']]
        script=dsc.decode(raw).data
        if not stock<=len(script)<=MAX_BYTES:
            fail('bounds','Unexpected auxiliary script extent')
        baseline=bytearray(script[:stock])
        units=[]
        fields=[]
        for kind,offset,ptr in rows:
            pos=base+offset+4
            address=unpack_from('<I',script,pos)[0]
            pack_into('<I',baseline,pos,ptr)
            at=base+address
            end=script.find(b'\0',at,at+MAX_TEXT+1)
            if address!=ptr and at<stock or not at<end:
                fail('pointer','Auxiliary literal has moved outside an allowed occurrence')
            body=script[at:end]
            try:
                value=body.decode('cp932')
            except UnicodeError:
                fail('encoding','The supplied label is not CP932')
            core=value.strip(SPACE)
            if not core or not _literal(value) or value.encode('cp932')!=body:
                fail('literal','Expected plain label text')
            key=f'{kind}-{offset:08x}'
            units.append(Unit(key,core,order=len(units)))
            fields.append(Field(key,pos,value[:len(value)-len(value.lstrip(SPACE))].encode('cp932'),value[len(value.rstrip(SPACE)):].encode('cp932')))
        if sha256(baseline).hexdigest()!=checksum:
            fail('integrity','The reference script or control layout changed')
        return Document(self.format_id,raw,tuple(units),tuple(fields))

    def render(self,document,translations,config):
        if type(document) is not Document or not isinstance(translations,Mapping):
            fail('snapshot','Expected a known auxiliary script')
        checked=self.parse(document.raw,config)
        if not _canonical_equal(checked,document):
            fail('snapshot','Stale auxiliary document')
        table={u.key:u.source for u in checked.units}
        changes={}
        for key,text in translations.items():
            if type(key) is not str or key not in table or key in changes:
                fail('unknown_key','Unknown or repeated label')
            if type(text) is not str or not text or len(text)>1024 or text.strip(SPACE)!=text or not _literal(text):
                fail('literal','Expected a plain label excluding markup')
            try:encoded=text.encode('cp932')
            except UnicodeError:fail('encoding','Expected exact CP932 label')
            if encoded.decode('cp932')!=text:fail('encoding','Label does not round trip')
            if table[key]!=text:
                changes[key]=encoded
                table[key]=text
        if not changes:return document.raw
        envelope=dsc.decode(checked.raw)
        script=bytearray(envelope.data)
        base=PINS[config['member']][0]
        for field in checked.state:
            if field.key in changes:
                pack_into('<I',script,field.operand,len(script)-base)
                script.extend(field.left+changes[field.key]+field.right+b'\0')
        rebuilt=dsc.encode(envelope,bytes(script))
        if {u.key:u.source for u in self.parse(rebuilt,config).units}!=table:
            fail('structure','Unexpected auxiliary text or label identity')
        return rebuilt

def setup(context):
    context.register_format(Story())
    context.register_format(Auxiliary())
