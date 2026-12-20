# SPDX-License-Identifier: GPL-3.0-only
"""Complete Christmas Tina book projection with twelve source-authored speaker names."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from struct import pack

from plugins.vn_unity_container.tina_complete_book import TinaCompleteBook, VARIANT as NATIVE_VARIANT
from scriptneko.sdk import Document, FormatError

FORMAT = 'resource_tina_actor_labels:english-book'
VARIANT = 'tina-english-native-self-introductions-v1'
NATIVE = TinaCompleteBook()
NATIVE_CONFIG = {'variant':NATIVE_VARIANT}


def stable_book(document):
    """Hash the book structure, excluding only editable text and derived grid totals."""
    fields = {(span.cell.start,span.cell.end) for span in document.state}
    fields.update((span.length_offset,span.length_offset+4) for span in document.state)
    cursor = 0
    frozen = sha256(b'Tina English book snapshot v1')
    for first,last in sorted(fields):
        if cursor>first or first>=last:
            raise FormatError('snapshot','Native Tina field extents overlap')
        frozen.update(pack('<I',first-cursor))
        frozen.update(document.raw[cursor:first])
        cursor = last
    frozen.update(pack('<I',len(document.raw)-cursor))
    frozen.update(document.raw[cursor:])
    return frozen.hexdigest()


class TinaActorLabels:
    api_version,version,format_id = 1,'1.0.0',FORMAT

    @staticmethod
    def validate_config(config):
        from .actor_layouts import BOOKS
        if (not isinstance(config,Mapping) or set(config)!={'variant','member'}
                or config['variant']!=VARIANT or not isinstance(config['member'],str) or config['member'] not in BOOKS):
            raise FormatError('config','Select an exact authored English Tina book')

    def capture(self,raw,config):
        from .actor_layouts import BOOKS
        self.validate_config(config)
        pin,labels = BOOKS[config['member']]
        native = NATIVE.parse(raw,NATIVE_CONFIG)
        if stable_book(native)!=pin:
            raise FormatError('source_changed','The source-authored Tina book differs outside its editable text')
        units = []
        found = set()
        for unit in native.units:
            if unit.key in labels:
                group,name = labels[unit.key]
                if unit.speaker!=group:
                    raise FormatError('source_changed','The original Tina voice group changed')
                unit = replace(unit,speaker=name)
                found.add(unit.key)
            units.append(unit)
        if found!=labels.keys():
            raise FormatError('source_changed','The original Tina speaker row is missing')
        return native,Document(FORMAT,raw,tuple(units),native.state)

    def parse(self,raw,config):
        return self.capture(raw,config)[1]

    def render(self,document,translations,config):
        if type(document) is not Document:
            raise FormatError('snapshot','Expected the original Tina book snapshot')
        native,expected = self.capture(document.raw,config)
        if document!=expected or document.state!=expected.state:
            raise FormatError('snapshot','The captured Tina book changed')
        revised = NATIVE.render(native,translations,NATIVE_CONFIG)
        rebuilt = self.parse(revised,config)
        if rebuilt.units!=tuple(replace(unit,source=translations.get(unit.key,unit.source)) for unit in expected.units):
            raise FormatError('verify','Tina characters or translations changed on native readback')
        return revised
