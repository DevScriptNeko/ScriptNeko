# SPDX-License-Identifier: GPL-3.0-only
"""Edit ordinary KiriKiri menu captions while keeping the exact stock key bindings."""

from collections.abc import Mapping
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit


FORMAT = 'vn_wee3_menu:legacy-menu-captions'
VARIANT = 'wee3-legacy-system-menus-v1'
STOCK_BOM = b'\xff\xfe'
SIZE_LIMIT = 256*1024
CAPTION = re.compile(r'new\s+KAGMenuItem\s*\(\s*this\s*,\s*"((?:[^"\\\r\n]|\\[^\r\n])+)"(?=\s*[,\)])')
SHORTCUT = re.compile(r'\(&[A-Za-z0-9]\)|\\t')
UNSAFE = re.compile(r'[\x00-\x1f\x7f-\x9f"\\&]')


def fail(message):
    raise FormatError('menu_captions',message)


def fields(raw):
    if type(raw) is not bytes or not raw.startswith(STOCK_BOM) or not 1<=len(raw)<=SIZE_LIMIT:
        fail('Expected a bounded UTF-16LE menu script with its original byte-order mark')
    try:
        body = raw[len(STOCK_BOM):].decode('utf-16-le','strict')
    except UnicodeError as error:
        raise FormatError('menu_captions','The menu script contains invalid UTF-16LE') from error
    found = []
    for match in CAPTION.finditer(body):
        value = match[1]
        if value in ('','-'):
            continue
        shortcut = SHORTCUT.search(value)
        width = shortcut.start() if shortcut else len(value)
        caption = value[:width]
        if not caption.strip() or UNSAFE.search(caption):
            fail('The menu contains an unsupported caption')
        left = match.start(1)
        found.append((left,left+width,caption))
    if len(found)!=60:
        fail('The menu does not match the sixty verified caption slots')
    return body,tuple(found)


def fingerprint(body, spans):
    expected = sha256()
    offset = 0
    for start,end,_ in spans:
        expected.update(body[offset:start].encode('utf-16-le'))
        expected.update(b'\0\0')
        offset = end
    expected.update(body[offset:].encode('utf-16-le'))
    return expected.hexdigest()


class LegacyMenusText:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if (not isinstance(config,Mapping) or set(config)!={'variant','shape_sha256'}
                or config['variant']!=VARIANT or not isinstance(config['shape_sha256'],str)
                or not re.fullmatch('[a-f0-9]{64}',config['shape_sha256'])):
            fail('Expected the verified WEE3 system-menu configuration')

    def parse(self,raw,config):
        self.validate_config(config)
        body,spans = fields(raw)
        if fingerprint(body,spans)!=config['shape_sha256']:
            fail('Menu bindings, original code or caption underlines differ from the verified installation')
        units = tuple(Unit(f'menu-{number:03}',caption,order=number)
                      for number,(_,_,caption) in enumerate(spans))
        return Document(FORMAT,raw,units,spans)

    def render(self,document,translations,config):
        if not isinstance(document,Document) or not isinstance(translations,Mapping):
            fail('Expected a native menu snapshot and caption translations')
        current = self.parse(document.raw,config)
        if current!=document or current.state!=document.state:
            fail('The menu snapshot changed before export')
        if set(translations)-{unit.key for unit in current.units}:
            fail('The menu contains unknown caption identifiers')
        body,_ = fields(current.raw)
        parts = []
        offset = 0
        for unit,(start,end,_) in zip(current.units,current.state,strict=True):
            caption = translations.get(unit.key,unit.source)
            if (not isinstance(caption,str) or not caption.strip() or len(caption)>500
                    or UNSAFE.search(caption) or caption=='-'):
                fail('Menu captions cannot alter quoting, keyboard shortcuts or layout delimiters')
            parts.extend((body[offset:start],caption))
            offset = end
        try:
            result = STOCK_BOM+(''.join(parts)+body[offset:]).encode('utf-16-le','strict')
        except UnicodeError as error:
            raise FormatError('menu_captions','The edited caption is not valid UTF-16LE') from error
        after = self.parse(result,config)
        if tuple(unit.source for unit in after.units)!=tuple(translations.get(unit.key,unit.source) for unit in current.units):
            fail('Rendered captions did not reopen with the original menu bindings')
        return result
