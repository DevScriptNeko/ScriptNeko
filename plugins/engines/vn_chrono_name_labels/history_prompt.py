# SPDX-License-Identifier: GPL-3.0-only
"""Editable Chrono Back History prompt with the live page name preserved."""

import codecs
from collections.abc import Mapping
from dataclasses import dataclass
import re
import unicodedata

from scriptneko.sdk import Document,FormatError,Unit

from .captions import DIGEST,fingerprint


FORMAT='vn_chrono_name_labels:back-history-prompt'
VARIANT='chrono-exact-back-history-prompt-v1'
KEY='ui-back-history-prompt'
PLACEHOLDER='{page}'
LEGACY_DIALOG_SELECTOR='まで戻りますか？'
FIELD=re.compile(r'(?m)^[ \t]*var prompt = "([^"\r\n]*)"([ \t]*\+[ \t]*historyOfStore\[0\]\.core\.currentPageName[ \t]*\+[ \t]*)"([^"\r\n]*)";[ \t]*\r?$')


@dataclass(frozen=True)
class State:
    text: str
    before: tuple[int,int]
    after: tuple[int,int]


def slices(text):
    found=list(FIELD.finditer(text))
    if len(found)!=1:
        raise FormatError('chrono_back_history_shape','No exact Back History prompt was found')
    return found[0]


def shape(text,match):
    left,right=match.span(1),match.span(3)
    return fingerprint('\x00'.join((text[:left[0]],text[left[1]:right[0]],text[right[1]:])))


def protected_selector(left,right):
    needle=LEGACY_DIALOG_SELECTOR
    return (needle in left or needle in right or any(
        left.endswith(needle[:size]) or right.startswith(needle[-size:]) for size in range(1,len(needle))))


class ChronoBackHistoryPrompt:
    api_version=1
    format_id=FORMAT
    version='1.0.0'

    def validate_config(self,config):
        if (not isinstance(config,Mapping) or set(config)!={'variant','shape_sha256'} or config['variant']!=VARIANT
                or not isinstance(config['shape_sha256'],str) or not DIGEST.fullmatch(config['shape_sha256'])):
            raise FormatError('config','Select the exact Chrono Back History prompt shape')

    def parse(self,raw,config):
        self.validate_config(config)
        if not isinstance(raw,bytes) or not raw.startswith(codecs.BOM_UTF16_LE) or len(raw)>1024*1024:
            raise FormatError('encoding','The Back History script must be UTF-16LE')
        try:
            text=raw[2:].decode('utf-16-le')
        except UnicodeDecodeError as error:
            raise FormatError('encoding','The Back History script contains invalid UTF-16LE') from error
        match=slices(text)
        if shape(text,match)!=config['shape_sha256'] or PLACEHOLDER in (match[1]+match[3]):
            raise FormatError('chrono_back_history_shape','The stock Back History script shape changed')
        source=match[1]+PLACEHOLDER+match[3]
        self.literal_parts(source)
        return Document(self.format_id,raw,(Unit(key=KEY,source=source),),State(text,match.span(1),match.span(3)))

    @staticmethod
    def literal_parts(value):
        if (not isinstance(value,str) or value.count(PLACEHOLDER)!=1 or len(value)>1024
                or any(char in value for char in '"\\')
                or any(unicodedata.category(char).startswith('C') for char in value)):
            raise FormatError('chrono_back_history_literal','Keep one {page} field and use plain prompt text')
        left,right=value.split(PLACEHOLDER)
        if protected_selector(left,right):
            raise FormatError('chrono_back_history_literal','The prompt would select a different native dialog')
        return left,right

    def render(self,document,translations,config):
        if type(document) is not Document or not isinstance(translations,Mapping):
            raise FormatError('snapshot','Use the exact Back History prompt document')
        checked=self.parse(document.raw,config)
        if document!=checked or document.state!=checked.state:
            raise FormatError('snapshot','The Back History document no longer matches the original bytes')
        targets=dict(translations)
        if not targets:
            return checked.raw
        if targets.keys()!={KEY}:
            raise FormatError('chrono_back_history_literal','The selected prompt field is unavailable')
        left,right=self.literal_parts(targets[KEY])
        a,b=checked.state.before
        c,d=checked.state.after
        text=checked.state.text
        output=codecs.BOM_UTF16_LE+(text[:a]+left+text[b:c]+right+text[d:]).encode('utf-16-le')
        if self.parse(output,config).units[0].source!=targets[KEY]:
            raise FormatError('chrono_back_history_shape','The prompt edit changed the live page-name expression')
        return output
