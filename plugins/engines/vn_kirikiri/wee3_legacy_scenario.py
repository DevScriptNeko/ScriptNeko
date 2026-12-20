# SPDX-License-Identifier: GPL-3.0-only
"""Exact KiriKiri scenario projections retaining the title's native name headers."""
from collections.abc import Mapping
from dataclasses import replace
import re

from .scenario import KagScenario
from scriptneko.sdk import Document, FormatError


ID='vn_kirikiri:wee3-legacy-authored-names'
CONFIG={'variant':'wee3-kag-visible-names-v1','encoding':'utf-16-le'}
BASE={'variant':'kag-text-v1','encoding':'utf-16-le'}
TAG_NAME=re.compile(r'[ \t]*([\w・]+)(?=[ \t\]])',re.UNICODE)
HEADER=re.compile(r'^【([^】\r\n]{1,240})】')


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
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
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
