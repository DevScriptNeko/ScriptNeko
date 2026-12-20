# SPDX-License-Identifier: GPL-3.0-only
"""Edit the selected English #US display values without moving tokens."""
from collections.abc import Mapping

from scriptneko.sdk import Document, FormatError, Unit


FORMAT='vn_nosleep_launcher:english-display-label'
SCOPE='english-display-v2'
SPECIAL=frozenset((*range(1,9),*range(14,32),0x27,0x2d,0x7f))


def heap_flag(raw):
    # ECMA-335 II.24.2.4 defines this trailing byte independently of size.
    return int(any(high or low in SPECIAL for low,high in zip(raw[::2],raw[1::2],strict=True)))


def line_widths(value):
    return tuple(len(line.encode('utf-16le'))//2 for line in value.split('\n'))


def encoded(raw):
    return raw + bytes([heap_flag(raw)])


def value_and_shape(raw):
    if not 3<=len(raw)<=125 or len(raw)%2!=1 or raw[-1]!=heap_flag(raw[:-1]):
        raise FormatError('literal','Invalid launcher #US string extent or flag')
    try:
        value=raw[:-1].decode('utf-16le')
    except UnicodeDecodeError as error:
        raise FormatError('literal','Invalid launcher text encoding') from error
    lines=value.split('\n')
    if len(lines) not in (1,3) or any(not line.strip() or not line.isprintable() for line in lines):
        raise FormatError('literal','Use the original number of printable launcher lines')
    return value,line_widths(value)


class DisplayLabelFormat:
    format_id=FORMAT
    version='1.0.0'
    api_version=1

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!={'variant':SCOPE}:
            raise FormatError('config','Select the exact English display layout')

    def parse(self,raw,config):
        self.validate_config(config)
        value,shape=value_and_shape(raw)
        return Document(FORMAT,raw,(Unit('label',value),),shape)

    def render(self,document,translations,config):
        original=self.parse(document.raw,config)
        if document!=original or document.state!=original.state or not isinstance(translations,Mapping) or set(translations)-{'label'}:
            raise FormatError('snapshot','Launcher text snapshot differs')
        target=translations.get('label',original.units[0].source)
        try:
            replacement=encoded(target.encode('utf-16le'))
        except (AttributeError,UnicodeError) as error:
            raise FormatError('literal','Invalid launcher label') from error
        _,shape=value_and_shape(replacement)
        if shape!=original.state:
            raise FormatError('geometry','Keep the original UTF-16 length of each launcher line')
        return replacement
