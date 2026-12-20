# SPDX-License-Identifier: GPL-3.0-only
"""One stock-pinned Softpal font-preview text value in SYSTEM.INI."""
from collections.abc import Mapping
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit
from .scenario import _CONTROLS


ID = 'vn_softpal:clockwork-sample-text'
CONFIG = {'variant':'clockwork-exact-quoted-system-ini-font-preview-v1'}
LINE = re.compile(rb'(?m)^SAMPLE_TEXT[ \t]*=[ \t]*"([^"\r\n]+)"\r$')
MASKED_SHA256 = '5ed1b5e42fcab85dc816655c6c2e738c1c4dc39a42ea2b1ab07246a3662382a4'
MAX_BYTES = 39
KEY = 'font-preview-text'


class ClockworkSampleText:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise FormatError('config','Select the exact Clockwork font preview setting')

    def parse(self,raw,config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw)>10000:
            raise FormatError('limit','A bounded native system settings file is required')
        fields = tuple(LINE.finditer(raw))
        if len(fields)!=1:
            raise FormatError('structure','The expected quoted font preview setting is missing or duplicated')
        field, = fields
        start,end = field.span(1)
        if sha256(raw[:start]+raw[end:]).hexdigest()!=MASKED_SHA256:
            raise FormatError('source','The native system settings outside the font preview value differ')
        text = field[1]
        if not text or len(text)>MAX_BYTES or not text.isascii():
            raise FormatError('representation','The font preview value exceeds the qualified ASCII representation')
        value = text.decode('ascii')
        return Document(ID,raw,(Unit(KEY,value,order=0),),(start,end))

    def render(self,document,translations,config):
        self.validate_config(config)
        if type(document) is not Document or document.format_id!=ID or not isinstance(translations,Mapping):
            raise FormatError('contract','A native Clockwork font preview and its edit mapping are required')
        if set(translations)-{KEY}:
            raise FormatError('key','The native system settings expose only the font preview value')
        stock = self.parse(document.raw,config)
        if stock.units!=document.units or stock.state!=document.state:
            raise FormatError('source','The font preview document no longer matches its original data')
        if not translations:
            return stock.raw
        value = translations[KEY]
        original, = stock.units
        if (type(value) is not str or not value.isascii() or not value.isprintable()
                or not value.strip() or len(value)>MAX_BYTES or any(char in value for char in '"\\;')
                or _CONTROLS.findall(value)!=_CONTROLS.findall(original.source)):
            raise FormatError('representation','Keep the native color controls and original ASCII byte allowance')
        start,end = stock.state
        return stock.raw[:start]+value.encode('ascii')+stock.raw[end:]
