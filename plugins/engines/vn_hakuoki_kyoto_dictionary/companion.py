# SPDX-License-Identifier: GPL-3.0-only
"""Bounded English text projection for five exact Kyoto SYSTEM_EN GBIN tables."""

from collections.abc import Mapping
from dataclasses import dataclass

from scriptneko.sdk import Document, FormatError, Unit

from .dictionary import FIELD, FOOTER, POINTER, MAX_BYTES, MAX_STRING, controls, require


FORMAT = 'vn_hakuoki_kyoto_dictionary:english-companion-gbin-text'
SHAPES = {
    'chapter': (17, 8, 144, 160, ((2, 0), (5, 4)), (4,)),
    'feeling': (12, 28, 336, 384,
                ((2, 0), (5, 4), (5, 8), (5, 12), (2, 16), (2, 18), (2, 20), (2, 22), (2, 24), (2, 26)), (4,)),
    'record': (32, 36, 1152, 1200,
               ((0, 0), (2, 4), (5, 8), (0, 12), (2, 16), (5, 20), (2, 24), (5, 28), (5, 32)), (8, 32)),
    'music': (25, 12, 304, 320, ((2, 0), (2, 2), (5, 4), (5, 8)), (8,)),
    'voice': (29, 12, 352, 368, ((2, 0), (2, 2), (5, 4), (0, 8)), (4,)),
}
PATHS = {
    'database/dbenexchapter.gbin': 'chapter',
    'database/dbenexfeeling.gbin': 'feeling',
    'database/dbenexrecord.gbin': 'record',
    'database/dbenlibmusic.gbin': 'music',
    'database/dbenoptionvoice.gbin': 'voice',
}
NULL = 0xffffffff


@dataclass(frozen=True, slots=True)
class Table:
    physical: tuple[bytes, ...]
    fields: tuple[tuple[int, int, str | None], ...]


def shape_for(config):
    require(isinstance(config, Mapping) and set(config)=={'variant'} and isinstance(config['variant'], str)
            and config['variant'] in SHAPES, 'config', 'Select a reviewed Kyoto English GBIN table.')
    return SHAPES[config['variant']]


def unpack(raw, shape):
    rows,width,descriptors,strings,layout,_selected = shape
    require(type(raw) is bytes and strings+FOOTER.size < len(raw) <= MAX_BYTES and len(raw)%16==0,
            'bounds', 'Expected bounded aligned Kyoto English GBIN bytes.')
    end = len(raw)-FOOTER.size
    footer = FOOTER.unpack_from(raw,end)
    require(footer[:10]==(b'GBNL',1,16,4,1,0,rows,width,len(layout),descriptors)
            and footer[11:]==(strings,4,0,0,0), 'format', 'Unknown Kyoto English GBIN footer.')
    extent = descriptors+len(layout)*FIELD.size
    require(tuple(FIELD.iter_unpack(raw[descriptors:extent]))==layout and not any(raw[extent:strings]),
            'format', 'Unknown Kyoto English GBIN descriptors or padding.')
    pointers = tuple((row,column,POINTER.unpack_from(raw,row*width+column)[0])
                     for row in range(rows) for format_id,column in layout if format_id==5)
    offsets = sorted({entry[2] for entry in pointers}-{NULL})
    require(0<len(offsets)==footer[10], 'format', 'Unknown Kyoto English GBIN string count.')
    values, physical, next_at = {NULL: None}, [], strings
    for offset in offsets:
        begin = strings+offset
        require(begin==next_at and begin<end, 'bounds', 'GBIN string references overlap or leave a hole.')
        stop = raw.find(b'\0',begin,end)
        require(0<=stop-begin<=MAX_STRING*4, 'bounds', 'A GBIN string exceeds its native extent.')
        data = raw[begin:stop]
        try:
            values[offset] = data.decode('utf-8')
        except UnicodeDecodeError as error:
            raise FormatError('format','GBIN string must use UTF-8.') from error
        physical.append(data)
        next_at = stop+1
    require(end-next_at<16 and not any(raw[next_at:end]), 'bounds', 'Unknown GBIN string padding.')
    return Table(tuple(physical),tuple((row,column,values[offset]) for row,column,offset in pointers))


def key_for(row,column):
    return f'row-{row:04d}-text-{column:02d}'


def rebuild(raw, shape, stock, values):
    _,width,_,strings,_,_ = shape
    retained = {value.encode('utf-8') for _,_,value in values if value is not None}
    ordered = dict.fromkeys(value for value in stock.physical if value in retained)
    by_column = sorted(values,key=lambda field:(field[1],field[0]))
    ordered.update(dict.fromkeys(value.encode('utf-8') for _,_,value in by_column if value is not None))
    payload = bytearray()
    for encoded in ordered:
        ordered[encoded] = len(payload)
        payload.extend(encoded+b'\0')
    prefix = bytearray(raw[:strings])
    for row,column,value in values:
        POINTER.pack_into(prefix,row*width+column,NULL if value is None else ordered[value.encode('utf-8')])
    footer = bytearray(raw[-FOOTER.size:])
    POINTER.pack_into(footer,40,len(ordered))
    result = bytes(prefix+payload+bytes((-len(payload))%16)+footer)
    require(unpack(result,shape).fields==values,'verification','Rendered GBIN did not survive fresh decoding.')
    return result


class KyotoCompanionGbin:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    @staticmethod
    def validate_config(config):
        shape_for(config)

    def parse(self, raw, config):
        shape = shape_for(config)
        native = unpack(raw,shape)
        units = []
        for row,column,text in native.fields:
            if column in shape[-1]:
                controls(text)
                units.append(Unit(key_for(row,column),text,order=len(units)))
        return Document(self.format_id,raw,tuple(units),native)

    def render(self, document, translations, config):
        require(isinstance(document,Document) and isinstance(translations,Mapping),
                'mapping','Expected a parsed Kyoto English GBIN and a translation map.')
        baseline = self.parse(document.raw,config)
        require(document==baseline and document.state==baseline.state, 'snapshot', 'Kyoto GBIN snapshot changed.')
        allowed = {unit.key:unit.source for unit in baseline.units}
        require(set(translations)<=allowed.keys(), 'mapping', 'Translation selection contains an unknown GBIN field.')
        for key,value in translations.items():
            require(controls(value)==controls(allowed[key]), 'control', 'Preserve every native GBIN text control.')
        if all(value==allowed[key] for key,value in translations.items()):
            return baseline.raw
        values = tuple((row,column,translations.get(key_for(row,column),stock))
                       for row,column,stock in baseline.state.fields)
        return rebuild(baseline.raw,shape_for(config),baseline.state,values)
