# SPDX-License-Identifier: GPL-3.0-only
"""Bounded format for the two Ciconia chapter-skip choice strings per language."""
from collections.abc import Mapping
import re
from unicodedata import category

from .ciconia_scenario import CiconiaXor84Scenario
from scriptneko.sdk import Document, FormatError, Unit


FORMAT = 'vn_ponscripter:ciconia-scenario-jump-choices'
CONFIGS = {locale:{'variant':'exact-ciconia-scenario-jump-select-v1','source_locale':locale}
           for locale in ('ja','en')}
LABEL = re.compile(rb'^\*scenario_jump_q[ \t]*(?:;[^\n]*)?$',re.MULTILINE)
NEXT_LABEL = re.compile(rb'^\*[A-Za-z0-9_]+(?:[ \t;]|$)',re.MULTILINE)
OVERRIDE = re.compile(rb'(?:^[ \t]*|:)[ \t]*defsub[ \t]+select(?:[ \t;:]|$)',re.MULTILINE|re.IGNORECASE)
ROW = (rb'select "([^"\n]*)",\*scenario_jump_name,"([^"\n]*)",\*scenario_start')
CHOICES = re.compile(rb'\nnotif %cur_language = 1 jumpf\nlangjp\n'+ROW+rb'\n~\n'+ROW+rb'\n')
PREFIX = {'ja':'\u3000'*6,'en':'^'}
KEYS = ('scenario-jump-choose-section','scenario-jump-start-from-beginning')
PUNCTUATION = frozenset(" .,?:-'’–—…。、！？・「」()")


def require(condition,code,message):
    if not condition:
        raise FormatError(code,message)


def language(config):
    options = dict(config) if isinstance(config,Mapping) else {}
    locale = options.get('source_locale')
    require(type(locale) is str and locale in CONFIGS and options==CONFIGS[locale],
            'config','Choose the English or Japanese chapter-skip menu')
    return locale


def choice_spans(plain):
    labels = tuple(LABEL.finditer(plain))
    require(len(labels)==1 and OVERRIDE.search(plain) is None,'lineage','The exact Ciconia chapter-skip command block is required')
    start = labels[0].end()
    following = NEXT_LABEL.search(plain,start)
    require(following is not None,'lineage','The chapter-skip label has no closing label boundary')
    matches = tuple(CHOICES.finditer(plain,start,following.start()))
    require(len(matches)==1,'lineage','Separate Japanese and English choices must keep the original jump targets')
    found = matches[0]
    result = {}
    for locale,groups in (('ja',(1,2)),('en',(3,4))):
        prefix = PREFIX[locale].encode('utf-8')
        pairs = []
        for index in groups:
            low,high = found.span(index)
            require(plain[low:high].startswith(prefix),'lineage','The original choice layout prefix changed')
            low += len(prefix)
            try:
                text = plain[low:high].decode('utf-8')
            except UnicodeError as error:
                raise FormatError('lineage','The choice is not valid UTF-8') from error
            require(allowed(text),'lineage','The chapter-skip choice contains unknown text controls')
            pairs.append((low,high,text))
        result[locale] = tuple(pairs)
    return result


def allowed(text):
    return (type(text) is str and 0<len(text)<=120 and text==text.strip()
            and all(category(char)[0] in 'LMN' or char in PUNCTUATION for char in text))


class CiconiaScenarioJumpChoices:
    api_version,version,format_id = 1,'1.0.0',FORMAT

    @staticmethod
    def validate_config(config):
        language(config)

    def parse(self,raw,config):
        locale = language(config)
        plain = CiconiaXor84Scenario()._serialize(raw)
        pairs = choice_spans(plain)[locale]
        units = tuple(Unit(key,source,order=order) for order,(key,(_,_,source)) in enumerate(zip(KEYS,pairs,strict=True)))
        return Document(self.format_id,raw,units,tuple((low,high) for low,high,_ in pairs))

    def render(self,document,translations,config):
        require(type(document) is Document,'snapshot','The native chapter-skip choice snapshot changed')
        fresh = self.parse(document.raw,config)
        require(fresh==document and fresh.state==document.state,
                'snapshot','The native chapter-skip choice snapshot changed')
        require(isinstance(translations,Mapping) and len(translations)<=len(KEYS),
                'text','Provide only chapter-skip choice translations')
        targets = dict(translations)
        for key,text in targets.items():
            require(key in KEYS,'unknown_key','Unknown chapter-skip choice')
            require(allowed(text),'text','Keep the choice readable and preserve all script delimiters and style prefixes')
        if not targets:
            return document.raw
        converter = CiconiaXor84Scenario()
        native = converter._serialize(document.raw)
        for key,(low,high) in reversed(tuple(zip(KEYS,fresh.state,strict=True))):
            if key in targets:
                native = native[:low]+targets[key].encode('utf-8')+native[high:]
        return converter._serialize(native)
