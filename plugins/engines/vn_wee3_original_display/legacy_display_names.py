# SPDX-License-Identifier: GPL-3.0-only
"""Edit the original WEE3 player-visible name return values without touching identifiers."""

from collections.abc import Mapping
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit


FORMAT='vn_wee3_original_display:legacy-visible-character-names'
VARIANT='wee3-original-visible-name-filter-v1'
MEMBER='main/Override.tjs'
BOM=b'\xff\xfe'
SIZE_LIMIT=512*1024
ANCHOR=re.compile(r'(?m)^function dispNameFilter\(name\)[ \t]*\{[ \t]*\r?$')
RETURN=re.compile(r'if\s*\(name\s*==\s*"([^"\\\r\n]+)"\)\s*\{\s*return\s*"([^"\\\r\n]+)";\s*\}')
FALLBACK=re.compile(r'\breturn[ \t]+name[ \t]*;')
SAFE_VALUE=re.compile(r'[^"\\\r\n]+')


def fail(message):
    raise FormatError('wee3_display_names',message)


def projection(raw):
    if type(raw) is not bytes or not raw.startswith(BOM) or len(raw)>SIZE_LIMIT:
        fail('Expected the original bounded UTF-16LE WEE3 title overrides')
    try:
        body=raw[len(BOM):].decode('utf-16-le','strict')
    except UnicodeError as error:
        raise FormatError('wee3_display_names','The WEE3 title overrides contain invalid UTF-16LE') from error
    starts=tuple(ANCHOR.finditer(body))
    if len(starts)!=1:
        fail('Expected the exact visible-name filter')
    start=starts[0].end()
    fallback=FALLBACK.search(body,start)
    if fallback is None:
        fail('The fallback name return is missing')
    rows=tuple((match[1],match.start(2),match.end(2),match[2])
               for match in RETURN.finditer(body,start,fallback.start()))
    if len(rows)!=35 or len({row[0] for row in rows})!=35:
        fail('Expected all 35 original visible-name alternatives')
    return body,rows


def invariant_fingerprint(body,rows):
    digest=sha256()
    offset=0
    for _,start,end,_ in rows:
        digest.update(body[offset:start].encode('utf-16-le'))
        digest.update(b'\0\0')
        offset=end
    digest.update(body[offset:].encode('utf-16-le'))
    return digest.hexdigest()


class LegacyVisibleNames:
    api_version,version,format_id=1,'1.0.0',FORMAT

    @staticmethod
    def validate_config(config):
        if (not isinstance(config,Mapping) or set(config)!={'variant','shape_sha256'}
                or config['variant']!=VARIANT or not isinstance(config['shape_sha256'],str)
                or not re.fullmatch(r'[0-9a-f]{64}',config['shape_sha256'])):
            fail('Use the exact original WEE3 visible-name filter')

    def parse(self,raw,config):
        self.validate_config(config)
        body,rows=projection(raw)
        if invariant_fingerprint(body,rows)!=config['shape_sha256']:
            fail('WEE3 code, native alias keys or display fallback have changed')
        units=tuple(Unit(f'display-name-{index:02}',value,order=index)
                    for index,(_,_,_,value) in enumerate(rows,1))
        return Document(FORMAT,raw,units,rows)

    def render(self,document,translations,config):
        if not isinstance(document,Document) or not isinstance(translations,Mapping):
            fail('Expected the original names document and target labels')
        baseline=self.parse(document.raw,config)
        if document!=baseline or document.state!=baseline.state:
            fail('The WEE3 visible-name snapshot changed')
        if set(translations)-{unit.key for unit in baseline.units}:
            fail('Unknown WEE3 name label')
        body,_=projection(baseline.raw)
        pieces=[]
        offset=0
        expected=[]
        for unit,(_,start,end,_) in zip(baseline.units,baseline.state,strict=True):
            value=translations.get(unit.key,unit.source)
            if (not isinstance(value,str) or not value.strip() or len(value)>120
                    or not value.isprintable() or SAFE_VALUE.fullmatch(value) is None):
                fail('A display name must fit on one quoted native line')
            expected.append(value)
            pieces.extend((body[offset:start],value))
            offset=end
        raw=BOM+(''.join(pieces)+body[offset:]).encode('utf-16-le')
        after=self.parse(raw,config)
        if [unit.source for unit in after.units]!=expected:
            fail('The rendered names did not reopen with the original keys')
        return raw
