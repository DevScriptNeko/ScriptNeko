# SPDX-License-Identifier: GPL-3.0-only
"""Position-only native authoring for The 25th Ward's title animation geometry."""

import json
from struct import Struct, pack, pack_into

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit

from .coffee2_stream_package import TextRecord
from .freeze import configuration, mapping
from .ward_logo_dots import WardResourcesWithTitleLogo


ARCHIVE = 'vn_unity_container:ward-resources-title-vectors'
FORMAT = 'vn_unity_container:ward-title-vector-positions'
VARIANT = 'ward-unity56-title-vector-positions-v1'
MEMBER = 'class-49/title-logo-lines-and-boxes.ward-positions'
PATH_ID = 1091
NAME = b'TitleLogoLineBoxData'
SHAPES = (('horizontal', 55, Struct('<4H')), ('vertical', 55, Struct('<4H')), ('box', 66, Struct('<8H')))
PAYLOAD_SIZE = 1952
COMMON = pack('<I',len(NAME)) + NAME + bytes(-len(NAME) % 4) + pack('<I',PAYLOAD_SIZE)
HEADER = COMMON + b'lbox' + pack('<3H',*(count for _,count,_ in SHAPES)) + bytes(6)
SIZE = len(COMMON) + PAYLOAD_SIZE + 4
CANVAS = (1920,1080)


def require(condition, message):
    if not condition:
        raise FormatError('ward_title_vectors',message)


def native(raw):
    require(type(raw) is bytes and len(raw) == SIZE and raw.startswith(HEADER) and raw[-4:] == bytes(4),
            'Expected the exact native title vector envelope')
    cursor = len(HEADER)
    items = []
    for group, count, fields in SHAPES:
        for index in range(count):
            x,y,w,h,*border = fields.unpack_from(raw,cursor)
            require(0 < w <= CANVAS[0]-x and 0 < h <= CANVAS[1]-y, 'Primitive exceeds the 1920 by 1080 title canvas')
            require((group == 'horizontal' and h == 6 and w > h) or (group == 'vertical' and w == 6 and h > w)
                    or (group == 'box' and border == [6,6,6,6]), 'Primitive orientation or borders differ')
            items.append((f'{group}-{index+1:02d}',cursor,(x,y,w,h,*border)))
            cursor += fields.size
    require(cursor == SIZE-4,'Native title vector table size differs')
    return tuple(items)


class WardTitleVectorPositions:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT
    can_write = True

    @staticmethod
    def validate_config(config):
        require(dict(configuration(config)) == {'variant': VARIANT}, 'Select the Ward title vector position format')

    def parse(self, raw, config):
        self.validate_config(config)
        items = native(raw)
        units = tuple(Unit(key,json.dumps(list(values[:2])),order=order)
                      for order,(key,_,values) in enumerate(items))
        return Document(FORMAT,raw,units,items)

    def render(self, document, translations, config):
        baseline = self.parse(document.raw,config)
        require(document == baseline and document.state == baseline.state,'Title vector source snapshot differs')
        changes = mapping(translations,len(baseline.units))
        require(set(changes) <= {row.key for row in baseline.units}, 'Unknown title vector coordinate key')
        output = bytearray(baseline.raw)
        for key,at,(_,_,w,h,*_) in baseline.state:
            if key not in changes:
                continue
            text = changes[key]
            require(type(text) is str and len(text) <= 24, 'Enter two coordinates as a JSON array, for example [40, 70]')
            try:
                value = json.loads(text)
            except (ValueError, RecursionError) as exc:
                raise FormatError('ward_title_vectors','Enter a two-integer JSON coordinate array',key) from exc
            require(type(value) is list and len(value) == 2 and all(type(n) is int for n in value),
                    'Enter two integer coordinates')
            x,y = value
            require(0 <= x <= CANVAS[0]-w and 0 <= y <= CANVAS[1]-h, 'Edited primitive exceeds the title canvas')
            pack_into('<2H',output,at,x,y)
        result = bytes(output)
        native(result)
        return result


class WardResourcesWithTitleVectors(WardResourcesWithTitleLogo):
    codec_id = ARCHIVE

    def inspect(self, sources, config, *, context):
        config = configuration(config)
        base = super().inspect(sources,config,context=context)
        asset = config['asset_file']
        index = base.state.asset_index
        candidates = [member for member in index.members if member.state.path_id == PATH_ID]
        if len(candidates) != 1 or candidates[0].state.class_id != 49 or candidates[0].size != SIZE:
            raise GameAssetError('ward_title_vectors','Exact title vector object not found')
        source, = candidates
        offset = index.state.data_offset + source.state.relative_offset
        raw = self.serialized.read(sources[asset],offset,SIZE)
        self.validate_text_replacement(TextRecord(asset,offset,NAME,b''),raw,raw)
        member = ArchiveMember(source.key,MEMBER,source.size,TextRecord(asset,offset,NAME,b''))
        return ArchiveIndex(self.codec_id,(*base.members,member),base.state)

    def max_text_replacement_size(self, entry):
        if not entry.envelope and entry.prefix == NAME:
            return SIZE
        return super().max_text_replacement_size(entry)

    def validate_text_replacement(self, entry, original, raw):
        if entry.envelope or entry.prefix != NAME:
            return super().validate_text_replacement(entry,original,raw)
        try:
            before, after = native(original),native(raw)
            require(all(older[2][2:] == newer[2][2:] for older,newer in zip(before,after,strict=True)),
                    'Title vector edits must preserve every primitive dimension and border')
        except FormatError as exc:
            raise GameAssetError('ward_title_vectors',str(exc)) from exc
