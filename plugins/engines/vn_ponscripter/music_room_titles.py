# SPDX-License-Identifier: GPL-3.0-only
"""Bound the English subtitles of the 15 directly selected Ciconia track titles."""
from collections.abc import Mapping
import re

from .ciconia_scenario import CiconiaXor84Scenario
from scriptneko.sdk import Document, FormatError, Unit

from .scenario_jump_choices import allowed,require


FORMAT = 'vn_ponscripter:ciconia-music-room-english-titles'
CONFIG = {'variant':'exact-ciconia-english-music-room-title-brackets-v1'}
NAMES = ('daisanzi','manshon','6gatu','u2san','sakusenkaigisitu','warudakumi','mizeraburu','sakusenkaigi',
         'komugiironohohoemi','itukanodaitihe','shougendai','annunn','yorunorinkaku','yuutopia','yuushayo')
KEYS = tuple('music-room-title-'+name for name in NAMES)
LABEL = re.compile(rb'^\*([A-Za-z0-9_]+)(?:[ \t;]|$)',re.MULTILINE)
OVERRIDE = re.compile(rb'(?:^[ \t]*|:)[ \t]*defsub[ \t]+lsp(?:[ \t;:]|$)',re.MULTILINE|re.IGNORECASE)
TRACK = re.compile(rb'^[ \t]*if %cur_language = 0 lsp bgm_title_lsp,":s(?:/[0-9]{1,3},[0-9]{1,3},0;)?'
    rb'#[0-9A-Fa-f]{6}\^[^"\n\[\]^]+\[([^"\n\[\]^]+)\]\^",%bgm_x,%bgm_y1(?:[ \t]*\+[ \t]*[0-9]+)?[ \t]*$',re.MULTILINE)


def spans(plain):
    require(OVERRIDE.search(plain) is None,'lineage','The Ciconia music room must use the built-in string sprite command')
    labels = tuple(LABEL.finditer(plain))
    bounds = {}
    for label,next_label in zip(labels,labels[1:]):
        name = label[1].decode('ascii')
        if not name.startswith('bgm_mode_') or name[9:] not in NAMES:
            continue
        require(name not in bounds,'lineage','The Ciconia music-room track label is duplicated')
        bounds[name] = label.end(),next_label.start()
    result = []
    for name in NAMES:
        label = 'bgm_mode_'+name
        require(label in bounds,'lineage','The Ciconia music-room track label is absent')
        match = tuple(TRACK.finditer(plain,*bounds[label]))
        require(len(match)==1,'lineage','The exact Ciconia track title sprite structure is required')
        route = re.compile(rb'^[ \t]*if %BtnRes = [0-9]+ goto \*'+label.encode('ascii')+rb'[ \t]*$',re.MULTILINE)
        require(len(tuple(route.finditer(plain)))==1,'lineage','The Ciconia track must be selected by its original button route')
        low,high = match[0].span(1)
        try:
            text = plain[low:high].decode('utf-8')
        except UnicodeError as error:
            raise FormatError('lineage','The music-room title is not valid UTF-8') from error
        require(allowed(text),'lineage','The Ciconia track title contains an unsupported control')
        result.append((low,high,text))
    return tuple(result)


class CiconiaMusicRoomTitles:
    api_version,version,format_id = 1,'1.0.0',FORMAT

    @staticmethod
    def validate_config(config):
        require(isinstance(config,Mapping) and dict(config)==CONFIG,'config','Choose the exact Ciconia English music-room titles')

    def parse(self,raw,config):
        self.validate_config(config)
        plain = CiconiaXor84Scenario()._serialize(raw)
        located = spans(plain)
        units = tuple(Unit(key,title,order=order) for order,(key,(_,_,title)) in enumerate(zip(KEYS,located,strict=True)))
        return Document(self.format_id,raw,units,tuple((low,high) for low,high,_ in located))

    def render(self,document,translations,config):
        require(type(document) is Document,'snapshot','The native music-room title snapshot changed')
        fresh = self.parse(document.raw,config)
        require(fresh==document and fresh.state==document.state,'snapshot','The native music-room title snapshot changed')
        require(isinstance(translations,Mapping) and len(translations)<=len(KEYS),
                'text','Provide only music-room title translations')
        targets = dict(translations)
        for key,text in targets.items():
            require(key in KEYS,'unknown_key','Unknown music-room title')
            require(allowed(text),'text','Keep the title readable and preserve all sprite delimiters')
        if not targets:
            return document.raw
        converter = CiconiaXor84Scenario()
        plain = converter._serialize(document.raw)
        edits = [(low,high,targets[key]) for key,(low,high) in zip(KEYS,fresh.state,strict=True) if key in targets]
        for low,high,text in sorted(edits,reverse=True):
            plain = plain[:low]+text.encode('utf-8')+plain[high:]
        return converter._serialize(plain)
