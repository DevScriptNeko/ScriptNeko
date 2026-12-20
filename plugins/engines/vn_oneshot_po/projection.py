# SPDX-License-Identifier: GPL-3.0-only
"""Deterministic, inert translation view over two qualified PO files."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import json
import re
import zlib

from scriptneko.sdk import Cancellation,Document,FormatError,Unit
from .po import LIMIT,ROWS,plain,split_source

ID='vn_oneshot_po:english-projection'
VARIANT='referenced-english-po-view-v1'
MAX_VIEW=16*1024*1024

PORTRAIT = re.compile(
    r'@(niko[2-6]?|cedric[2-4]?|plight[23]?|ling[23]?|kip2?|george[1-6]'
    r'|alula|rue|calamus|mason|magpie|maize|shepherd|watcher|bookbot|kelvin)'
    r'(?:_[A-Za-z0-9_]{1,50})? ',
    re.IGNORECASE | re.ASCII,
)


def portrait_speaker(prefix):
    """Recognize qualified named portraits and their expression variants."""
    match = PORTRAIT.fullmatch(prefix)
    if match is None:
        return None
    return match[1].rstrip('0123456789').capitalize()


def fail(code,message):raise FormatError(code,message)

def encode(rows):
    raw=json.dumps({'version':1,'rows':rows},ensure_ascii=False,separators=(',',':')).encode('utf8','strict')
    if len(raw)>MAX_VIEW:fail('limit','Projected PO view exceeds its limit')
    return raw

def unique(pairs):
    out={}
    for k,v in pairs:
        if k in out:raise ValueError('duplicate JSON property')
        out[k]=v
    return out

@dataclass(frozen=True,slots=True)
class State:
    digest:bytes
    rows:tuple

class EnglishProjection:
    api_version=1
    format_id=ID
    version='1.0.0'
    def __init__(self,cancellation=None):self.cancellation=cancellation or Cancellation()

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!={'variant':VARIANT}:fail('config','Select the exact safe PO view')

    def parse(self,raw,config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw)>MAX_VIEW:fail('limit','Projected PO view exceeds its limit')
        try:data=json.loads(raw.decode('utf8','strict'),object_pairs_hook=unique)
        except (UnicodeError,ValueError,TypeError) as error:raise FormatError('encoding','Invalid projected PO view') from error
        if type(data) is not dict or set(data)!={'version','rows'} or type(data['version']) is not int or data['version']!=1 or type(data['rows']) is not list or len(data['rows'])>ROWS:
            fail('structure','Invalid projected PO view structure')
        rows=[];units=[];seen=set()
        for row in data['rows']:
            self.cancellation.check()
            if type(row) is not list or len(row)!=4:fail('structure','Invalid projected PO row')
            key,prefix,source,target=row
            if (type(key) is not str or not re.fullmatch('[0-9a-f]{8}',key) or key in seen
                    or type(prefix) is not str or not plain(source) or split_source(prefix+source)!=(prefix,source)
                    or int(key,16)!=zlib.crc32((prefix+source).encode('utf8'))
                    or (target is not None and not plain(target))):
                fail('structure','Unsafe or duplicate projected PO row')
            seen.add(key);rows.append((key,prefix,source,target));units.append(Unit(key,source,target=target,speaker=portrait_speaker(prefix),order=len(units)))
        if encode([list(row) for row in rows])!=raw:fail('structure','Projected PO view is not canonical')
        return Document(self.format_id,raw,tuple(units),State(sha256(raw).digest(),tuple(rows)))

    def render(self,document,translations,config):
        if type(document) is not Document or type(document.raw) is not bytes:fail('snapshot','Expected a parsed PO projection')
        checked=self.parse(document.raw,config)
        if (document.format_id!=self.format_id or document.api_version!=1 or type(document.state) is not State
                or document.state!=checked.state or document.units!=checked.units or document.diagnostics!=checked.diagnostics):
            fail('snapshot','Projected PO source snapshot differs')
        if not isinstance(translations,Mapping):fail('contract','Translations require a mapping')
        known={row[0] for row in checked.state.rows}
        if any(type(key) is not str or key not in known for key in translations):fail('unknown_key','Unknown translation key')
        rows=[]
        for key,prefix,source,target in checked.state.rows:
            self.cancellation.check();value=translations.get(key,target)
            if value is not None and not plain(value):fail('unsafe_text','Target contains unqualified control syntax or Ruby interpolation')
            rows.append([key,prefix,source,value])
        return encode(rows)
