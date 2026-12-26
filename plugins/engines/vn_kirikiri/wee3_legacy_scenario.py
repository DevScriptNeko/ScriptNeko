# SPDX-License-Identifier: GPL-3.0-only
"""Exact KiriKiri scenario projections retaining the title's native name headers."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import re

from .scenario import KagScenario
from scriptneko.sdk import Document, FormatError


ID='vn_kirikiri:wee3-legacy-authored-names'
CONFIG={'variant':'wee3-kag-visible-names-v1','encoding':'utf-16-le'}
CONTINUATIONS = {'variant': 'wee3-kag-visible-names-v2', 'encoding': 'utf-16-le'}
BASE={'variant':'kag-text-v1','encoding':'utf-16-le'}
TAG_NAME=re.compile(r'[ \t]*([\w・]+)(?=[ \t\]])',re.UNICODE)
HEADER=re.compile(r'^【([^】\r\n]{1,240})】')


# Each reviewed line starts with one authored name and opens a quote.
# The same quote closes after the last in-line control. Mask only prose
# so translations can replace punctuation without changing the links.
_TURNS = {
    '0feed8e313d627b766ee8bb0bcbcdbf1fd751c71bea691496f7d102c9f906665': (545, 764),
    '1bb4572e4c353132c98ff32526092fbed7da028090f4e73e7d5233f682b21958': (352, 396),
    '234b679716c7b077a7757d98f322ddd7573f153b872938ceea7192db7302fdfa': (478,),
    '37940151e5cdd01ad566492eb3c62c099fc90d60f7fa33ce252e088605f651c3': (436, 451, 808),
    '46d431038899cd87734a81d821eeb8650be4d9cfe6dcf40d2bb01af4ef0a7648': (422,),
    '505e2a05b335318f258aa677d98afbca985437b39f41aa9e01455a76ab540e24': (355, 384, 404, 460, 499, 522, 574, 618),
    '8ba2ff4c1766fb5a0e1dc16d09bda489ee3ab9ab7afd062123e88c8cd2b05a88': (357, 483, 493),
    'a14a0a0ae520ec4314f6df3631e0b51867543afcb9463d7c0d5ea5b0e37861ef': (188,),
    'aa6df72a7d27e0f618b452d98552fad1d8e2bdd939fd9c5d82e7f41fda6ee40b': (358,),
    'b5f91623bcca3fe721f420438770537f5e60f84d15a2059467eddc145bdb58b6': (308,),
    'c3597f5434cf1e5d8c841afed41d479f6eebe68d47428ca8eaafd8a2099cba89': (322,),
    'c6ab1b0f4d1928d533c2b4bbc4bcaca409b23829969dfc893f6b873b0cfd6a9d': (154,),
    'c8d824194748f00ce679c12b042e284af0af88b33ea00377f400ab85b03cab53': (136,),
    'ce277ccc278b950d9542baaa7b69d390f125e4a7cc37329da0ba6d844f341385': (507, 699),
    'e361bbdc45baa87308b3bb70c283a8e806fa0dddc442dd1b00f42d9f25557b46': (793, 805),
    'ed54c8ff1f65e81b4d6bd314aa67a954888e069336a27927e2877263aa85ce82': (138, 148, 162, 222, 495),
    'ef474d21fe22d71baaa616e30dbe5c7084b17b970991e4f79fb54e5df54fbc69': (136, 235, 243),
    'f991c1181353e1661f3584c1ef7d07fcee273c6410e41c49723819f248d5a286': (284,),
    'fa00fa04e47a996ee9a9b255e936aa293d710fb323d3312a775f69b20c34443a': (297,),
    'fdc89421ca3f99b8fbfaa94ae07345cc8f107bf85c301bbf86af2715e51aa462': (83,),
    'fe10c100475f128fe5d8fdca121d147cf9ae0cd12bfd3234166f1f2eddfe19b1': (191, 288, 554),
    'ff5da5c66093fd31c92462b9f672d155b4264b87f55f2fd99fbbaeb636e49b39': (43, 58),
}


def _turn_template(doc, headers):
    text = doc.state.text
    mask = sha256()
    pos = 0
    for (_, start, stop, _), (_, header) in zip(doc.state.spans, headers, strict=True):
        mask.update(text[pos:start + len(header)].encode('utf-16-le'))
        mask.update(b'\0\0')
        pos = stop
    mask.update(text[pos:].encode('utf-16-le'))
    return mask.hexdigest()


def _bind_continuations(doc, headers, units):
    if doc.state.bom != b'\xff\xfe':
        return
    lines = _TURNS.get(_turn_template(doc, headers))
    if not lines:
        return
    speaker = active = None
    for i, unit in enumerate(units):
        number = int(unit.key.split('-')[1])
        if number != active:
            active = number
            speaker = unit.speaker if number in lines else None
        elif speaker:
            units[i] = replace(unit, speaker=speaker)


class Grammar(KagScenario):
    @staticmethod
    def _tag(text,start):
        candidate=TAG_NAME.match(text,start+1)
        if candidate is None or candidate[1].isascii():
            return KagScenario._tag(text,start)
        left,right=candidate.span(1)
        probe=text[:left]+'X'*(right-left)+text[right:]
        end,_=KagScenario._tag(probe,start)
        return end,candidate[1].casefold()


class LegacyWee3Scenario:
    api_version=1
    format_id=ID
    version='1.0.0'

    def __init__(self):
        self.kag=Grammar()

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config) not in (CONFIG, CONTINUATIONS):
            raise FormatError('config','Select the exact WEE3 legacy UTF-16LE scenario variant')

    @staticmethod
    def named_header(source, first):
        found=HEADER.match(source) if first else None
        if found is None:
            return '',None,source
        native_name, _, _ = found[1].partition('/')
        body=source[found.end():]
        if not (0<len(native_name)<=120 and native_name.strip()
                and all(c.isprintable() and c not in '【】[]' for c in found[1])
                and body.strip()):
            raise FormatError('speaker','Unqualified native WEE3 name header or empty dialogue body')
        width=found.end()+len(body)-len(body.lstrip(' \t'))
        return source[:width],native_name,source[width:]

    def parse(self,raw,config):
        self.validate_config(config)
        doc=self.kag.parse(raw,BASE)
        snippets=[]
        units=[]
        for unit,span in zip(doc.units,doc.state.spans,strict=True):
            key,_,_,first=span
            assert key==unit.key
            header,speaker,body=self.named_header(unit.source,first)
            snippets.append((key,header))
            units.append(replace(unit,source=body,speaker=speaker))
        if dict(config) == CONTINUATIONS:
            _bind_continuations(doc, snippets, units)
        return Document(ID,raw,tuple(units),(doc,tuple(snippets)))

    def render(self,document,translations,config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations,Mapping):
            raise FormatError('contract','Expected an exact WEE3 native KAG document')
        baseline=self.parse(document.raw,config)
        if document!=baseline or document.state!=baseline.state:
            raise FormatError('snapshot','Original WEE3 KAG projection changed')
        previous,headers=baseline.state
        units={u.key:u for u in baseline.units}
        prefixes=dict(headers)
        targets={}
        if set(translations)-set(units):
            raise FormatError('key','Unknown WEE3 KAG span')
        for key,value in translations.items():
            if type(value) is not str or '【' in value or '】' in value or not value.strip() or value!=value.strip(' \t'):
                raise FormatError('controls','WEE3 targets must preserve authored name headers and outer whitespace')
            targets[key]=prefixes[key]+value
        out=self.kag.render(previous,targets,BASE)
        after=self.parse(out,config)
        if (self.headers(after)!=self.headers(baseline)
                or tuple((u.key,u.source,u.speaker) for u in after.units)!=
                  tuple((u.key,translations.get(u.key,u.source),u.speaker) for u in baseline.units)):
            raise FormatError('verification','WEE3 output introduced new controls or changed native roles')
        return out

    @staticmethod
    def headers(document):
        return document.state[1]
