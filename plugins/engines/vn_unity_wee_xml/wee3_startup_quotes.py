# SPDX-License-Identifier: GPL-3.0-only
"""Only the two visible, actorless quote marks in the exact WEE3 HD startup."""
from collections.abc import Mapping
from hashlib import sha256

from scriptneko.sdk import Document, FormatError, Unit
from .textasset_v17 import decode, encode


ID='vn_unity_wee_xml:wee3-hd-startup-quote-marks'
CONFIG={'variant':'wee3-hd-startup-quote-marks-v1'}
ORIGINAL_SHA='dd316f5dc45486dde0b17c584fe512464b3015001f4b7d869ef1f8be4598c537'
SHAPE=(('opening',18,'「',frozenset('「『〈《“„«‹‘"')),
       ('closing',23,'」',frozenset('」』〉》”’»›"')))


class Wee3StartupQuotes:
    api_version=1
    version='1.0.0'
    format_id=ID

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise FormatError('config','Select the exact WEE3 HD startup quote slots',ID)

    def parse(self,raw,config):
        self.validate_config(config)
        native=decode(raw)
        if native.prefix!=b'\x05\0\0\0first\0\0\0' or native.bom:
            raise FormatError('variant','Expected the exact WEE3 startup TextAsset',ID)
        lines=native.text.split('\n')
        if len(lines)!=129:
            raise FormatError('variant','WEE3 startup line geometry changed',ID)
        visible=[]
        for order,(key,i,old,allowed) in enumerate(SHAPE):
            glyph,sep,tail=lines[i].partition('\r')
            if sep!='\r' or tail or glyph not in allowed:
                raise FormatError('variant','Expected one qualified quote mark at the pinned startup line',key)
            lines[i]=old+'\r'
            visible.append(Unit(key,glyph,speaker=None,order=order))
        if sha256('\n'.join(lines).encode('utf8')).hexdigest()!=ORIGINAL_SHA:
            raise FormatError('variant','Content outside the two native startup marks differs',ID)
        return Document(ID,raw,tuple(visible),state=None)

    def render(self,document,translations,config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations,Mapping):
            raise FormatError('contract','A startup quote snapshot and replacement map are required',ID)
        canonical=self.parse(document.raw,config)
        if document!=canonical or document.state!=canonical.state:
            raise FormatError('snapshot','The startup quote source snapshot changed',ID)
        if set(translations)-{unit.key for unit in canonical.units}:
            raise FormatError('key','Replace only a qualified startup quote mark',ID)
        native=decode(document.raw)
        lines=native.text.split('\n')
        for unit,(key,i,_,allowed) in zip(canonical.units,SHAPE,strict=True):
            value=translations.get(key,unit.source)
            if type(value) is not str or value not in allowed:
                raise FormatError('controls','Use one supported quote mark with no control syntax',key)
            lines[i]=value+'\r'
        output=encode(native,'\n'.join(lines))
        parsed=self.parse(output,config)
        if tuple(unit.source for unit in parsed.units)!=tuple(translations.get(unit.key,unit.source) for unit in canonical.units):
            raise FormatError('projection','The startup quote marks did not round-trip',ID)
        return output
