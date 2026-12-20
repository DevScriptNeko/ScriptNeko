# SPDX-License-Identifier: GPL-3.0-only
"""Script-referenced options and interface labels. No changes to the existing codecs."""
from dataclasses import replace
from hashlib import sha256
import json
from scriptneko.sdk import Document, Unit, FormatError
from . import binary
from .linked_text import BASE
from .manual_map import exchange, WithManualPackage
from .somnium2_mixed import Somnium2MixedText, NativeMap
from .somnium2_literal_map import Somnium2LiteralMap, CONFIG, FORMAT, KEY, State
from .text_controls import literal
from .choice_layouts import LAYOUTS

NIL = 'vn_somnium2_typed:manual-choice-nil'
def check(ok):
    if not ok:
        raise FormatError('layout','Unexpected Somnium 2 scene layout or null field')

class SceneMap(Somnium2LiteralMap):
    def parse(self,raw,config):
        self.validate_config(config)
        try:
            inner=binary.unpack(raw)
            rows=binary.read_map(inner)
        except (binary.Refused,UnicodeError) as error:
            raise FormatError('format','Expected Somnium 2 message map') from error
        layout=json.dumps([(k,bool(v)) for k,v,_,_ in rows],ensure_ascii=False,separators=(',',':')).encode()
        digest=sha256(layout).hexdigest()
        check(digest in LAYOUTS)
        entries=[]
        units=[]
        numeric=[i for i,(k,v,_,_) in enumerate(rows) if KEY.fullmatch(k) and literal(v)]
        for idx in (*numeric,*LAYOUTS[digest]):
            key,value,_,_=rows[idx]
            check(literal(value))
            unit='entry-'+sha256(key.encode()).hexdigest()
            entries.append((unit,key))
            units.append(Unit(unit,value,order=len(units)))
        return Document(FORMAT,raw,tuple(units),State(inner,tuple(entries)))

class SceneBase(NativeMap):
    def __init__(self):
        super().__init__()
        self.messagepack=SceneMap()

    def parse(self,raw,config):
        check(dict(config)==BASE)
        try:
            return super().parse(raw,config)
        except FormatError:
            shadow=self.messagepack.parse(exchange(raw,False),CONFIG)
            check(len(shadow.units)==43)
            return replace(shadow,raw=raw,format_id=NIL)

    def render(self,document,replacements,config):
        if document.format_id!=NIL:
            return super().render(document,replacements,config)
        check(dict(config)==BASE and type(document)is Document)
        snapshot=self.parse(document.raw,config)
        check(snapshot==document and snapshot.state==document.state)
        shadow=self.messagepack.parse(exchange(document.raw,False),CONFIG)
        payload=self.messagepack.render(shadow,replacements,CONFIG)
        if payload==shadow.raw:
            return document.raw
        native=exchange(payload,True)
        check(binary.unpack(exchange(native,False))==binary.unpack(payload))
        check(self.parse(native,config).units==self.messagepack.parse(payload,CONFIG).units)
        return native

class SceneText(Somnium2MixedText):
    format_id='vn_somnium2_typed:scene-choice-text'
    def __init__(self):
        self.base=SceneBase()

class ScenePackage(WithManualPackage):
    codec_id='vn_somnium2_typed:scene-choice-package'
    def __init__(self,check=lambda:None):
        super().__init__(check)
        self.format=SceneText()

