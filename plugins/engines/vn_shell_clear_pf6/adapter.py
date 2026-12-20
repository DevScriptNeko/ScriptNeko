# SPDX-License-Identifier: GPL-3.0-only
"""Exact fixed-extent editing of two known clear Artemis PF6 archives."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import re
from struct import pack, unpack_from
from zlib import crc32

from PIL import Image

from scriptneko.sdk import (ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, ImageDocument,
                            ImageFrame, Unit, decode_png_rgba)


CHUNK = 1024**2
MAX_INDEX = 1024**2
MAX_MEMBER = 512*1024
UNIT = 'uihelp.adv.lock'
LABEL = re.compile(rb'\Alang\s*=\s*\{\s*uihelp\s*=\s*\{\s*adv\s*=\s*\{\s*lock\s*=\s*"([^"\\\r\n]+)"')
SIGNATURE = b'\x89PNG\r\n\x1a\n'
FILL = b'snPd'
from .roster import ROSTER


def digest(raw):
    return sha256(raw).hexdigest()


def scope(config, *, member=False):
    keys = {'app_id','member'} if member else {'app_id'}
    if (not isinstance(config,Mapping) or set(config) != keys
            or not isinstance(config['app_id'],str) or config['app_id'] not in ROSTER):
        raise GameAssetError('config','Select a qualified clear PF6 edition.')
    edition = ROSTER[config['app_id']]
    if not member:
        return edition
    if not isinstance(config['member'],str) or config['member'] not in edition['assets']:
        raise GameAssetError('config','Select an admitted native PF6 member.')
    return edition['assets'][config['member']]


def literal(raw, details):
    if type(raw) is not bytes or len(raw) != details['size']:
        raise FormatError('extent','The native table must retain its exact size.')
    match = LABEL.match(raw)
    if match is None:
        raise FormatError('structure','The exact native help label is absent.')
    start, end = match.span(1)
    if digest(raw[:start]+raw[end:]) != details['rest_sha256']:
        raise FormatError('integrity','Bytes outside the exact help field differ.')
    try:
        text = match[1].decode('utf-8')
    except UnicodeError as error:
        raise FormatError('encoding','The native label must be UTF-8.') from error
    if not text.strip() or not text.isprintable():
        raise FormatError('text','The native label must be nonempty plain text.')
    return start, end, text


class HelpLabel:
    api_version = 1
    version = '1.0.0'
    format_id = 'vn_shell_clear_pf6:help-lock'

    @staticmethod
    def validate_config(config):
        if scope(config,member=True)['kind'] != 'dialogue':
            raise FormatError('config','Select an exact native help table.')

    def parse(self, raw, config):
        self.validate_config(config)
        start,end,text = literal(raw,scope(config,member=True))
        return Document(self.format_id,raw,(Unit(UNIT,text),),(start,end))

    def render(self, document, replacements, config):
        original = self.parse(document.raw,config)
        if document != original or document.state != original.state or not isinstance(replacements,Mapping):
            raise FormatError('snapshot','Expected the original native help table.')
        if replacements.keys() - {UNIT}:
            raise FormatError('key','The selected help field is the only editable value.')
        if not replacements:
            return original.raw
        start,end = original.state
        value = replacements[UNIT]
        if not isinstance(value,str) or not value.strip() or not value.isprintable() or '"' in value or '\\' in value:
            raise FormatError('text','Use plain text without quotation marks, escapes or line breaks.')
        try:
            encoded = value.encode('utf-8')
        except UnicodeError as error:
            raise FormatError('encoding','The native label must be UTF-8.') from error
        if len(encoded) != end-start:
            raise FormatError('extent',f'This help label requires exactly {end-start} UTF-8 bytes.')
        return original.raw[:start]+encoded+original.raw[end:]


def chunks(raw, *, single_idat=True):
    if type(raw) is not bytes or not raw.startswith(SIGNATURE):
        raise GameAssetError('image','Expected native PNG.')
    result, cursor = [], len(SIGNATURE)
    while cursor < len(raw):
        if cursor > len(raw)-12:
            raise GameAssetError('image','Truncated PNG chunk.')
        end = cursor+12+unpack_from('>I',raw,cursor)[0]
        if end > len(raw):
            raise GameAssetError('image','PNG chunk exceeds its extent.')
        chunk = raw[cursor:end]
        if crc32(chunk[4:-4]) != unpack_from('>I',chunk,len(chunk)-4)[0]:
            raise GameAssetError('image','Invalid PNG chunk checksum.')
        result.append((chunk[4:8],chunk))
        cursor = end
    kinds = [kind for kind,_ in result]
    if (not kinds or kinds[0] != b'IHDR' or kinds[-1] != b'IEND'
            or any(kinds.count(kind)!=1 for kind in (b'IHDR',b'IEND'))
            or b'IDAT' not in kinds or (single_idat and kinds.count(b'IDAT') != 1)):
        raise GameAssetError('image','Unexpected native PNG chunk structure.')
    return result


def png_data(raw, details):
    if type(raw) is not bytes or len(raw) != details['size']:
        raise GameAssetError('extent','The native PNG must retain its exact size.')
    records = chunks(raw)
    if digest(b''.join(item for kind,item in records if kind not in (b'IDAT',FILL))) != details['rest_sha256']:
        raise GameAssetError('integrity','Native PNG geometry or metadata differs.')
    fill = [item for kind,item in records if kind == FILL]
    if fill and (len(fill)!=1 or records[-2][0] != FILL or any(fill[0][8:-4])):
        raise GameAssetError('image','Invalid fixed-size PNG padding.')
    width,height,pixels = decode_png_rgba(raw)
    if [width,height] != details['dimensions']:
        raise GameAssetError('geometry','Native PNG dimensions differ.')
    return width,height,pixels,records


def padding(size):
    payload = FILL+bytes(size-12)
    return pack('>I',size-12)+payload+pack('>I',crc32(payload))


class FixedPng:
    api_version = 1
    version = '1.0.0'
    codec_id = 'vn_shell_clear_pf6:fixed-png'
    can_write = True

    @staticmethod
    def validate_config(config):
        if scope(config,member=True)['kind'] != 'image':
            raise GameAssetError('config','Select an admitted native PF6 PNG.')

    def decode(self, raw, config):
        self.validate_config(config)
        width,height,pixels,_ = png_data(raw,scope(config,member=True))
        return ImageDocument(self.codec_id,raw,(ImageFrame('frame',raw,width,height),),pixels)

    def encode(self, document, replacements, config):
        original = self.decode(document.raw,config)
        if document != original or document.state != original.state or not isinstance(replacements,Mapping):
            raise GameAssetError('snapshot','Expected the original native PNG snapshot.')
        if replacements.keys() - {'frame'}:
            raise GameAssetError('key','Only the single native PNG frame is editable.')
        if not replacements:
            return original.raw
        details = scope(config,member=True)
        width,height,pixels = decode_png_rgba(replacements['frame'])
        if [width,height] != details['dimensions']:
            raise GameAssetError('geometry','Keep the original PNG dimensions.')
        if pixels[3::4] != original.state[3::4]:
            raise GameAssetError('alpha','Keep the original PNG transparency.')
        if pixels == original.state:
            return original.raw
        with Image.frombytes('RGBA',(width,height),pixels) as image:
            with image.convert(details['mode']) as native:
                donor = BytesIO()
                native.save(donor,format='PNG',optimize=True)
        compressed = b''.join(item[8:-4] for kind,item in chunks(donor.getvalue(),single_idat=False) if kind == b'IDAT')
        idat = pack('>I',len(compressed))+b'IDAT'+compressed+pack('>I',crc32(b'IDAT'+compressed))
        records = [(kind,item) for kind,item in chunks(original.raw) if kind != FILL]
        fixed = [idat if kind == b'IDAT' else item for kind,item in records]
        free = details['size']-len(SIGNATURE)-sum(map(len,fixed))
        if free < 12:
            raise GameAssetError('extent','The edited PNG does not fit its exact native byte extent.')
        produced = SIGNATURE+b''.join((*fixed[:-1],padding(free),fixed[-1]))
        if png_data(produced,details)[2] != pixels:
            raise GameAssetError('verify','Native PNG did not reopen to the approved pixels.')
        return produced


@dataclass(frozen=True)
class State:
    index_sha256: str
    records: tuple


def need(source, amount):
    value = source.read(amount)
    if len(value) != amount:
        raise GameAssetError('bounds','Native PF6 extent is truncated.')
    return value


def stream_hash(source):
    source.seek(0)
    result = sha256()
    while data := source.read(CHUNK):
        result.update(data)
    return result.hexdigest()


class ClearPf6:
    api_version = 1
    version = '1.0.0'
    codec_id = 'vn_shell_clear_pf6:fixed-members'
    can_write = True

    @staticmethod
    def validate_config(config):
        scope(config)

    def inspect(self, source, config):
        edition = scope(config)
        source.seek(0)
        if need(source,3) != b'pf6':
            raise GameAssetError('variant','Only clear PF6 is admitted.')
        size = unpack_from('<I',need(source,4))[0]
        if not 4 <= size <= MAX_INDEX or source.seek(0,2) != edition['size']:
            raise GameAssetError('edition','Native PF6 archive size differs.')
        source.seek(0)
        raw = need(source,7+size)
        if digest(raw) != edition['index_sha256'] or unpack_from('<I',raw,7)[0] != edition['count']:
            raise GameAssetError('edition','Native PF6 directory differs.')
        cursor, records, seen = 11, [], set()
        for _ in range(edition['count']):
            name_size = unpack_from('<I',raw,cursor)[0]
            start,end = cursor+4,cursor+4+name_size
            if not 0 < name_size < 1024 or end+12 > len(raw):
                raise GameAssetError('bounds','Native PF6 directory member exceeds its extent.')
            name = raw[start:end].decode('cp932').replace('\\','/')
            offset, length = unpack_from('<II',raw,end+4)
            folded = name.casefold()
            if (any(part in ('','..','.') for part in name.split('/')) or ':' in name or folded in seen
                    or not len(raw) <= offset <= offset+length <= edition['size']):
                raise GameAssetError('bounds','Native PF6 directory member differs.')
            seen.add(folded)
            records.append((offset,offset+length,name))
            cursor = end+12
        ordered = tuple(sorted(records))
        if any(before[1] > after[0] for before,after in zip(ordered,ordered[1:])):
            raise GameAssetError('bounds','Native PF6 members overlap.')
        selected = [ArchiveMember(name,name,end-start,(start,end)) for start,end,name in ordered
                    if name in edition['assets'] and (end-start,start)==(edition['assets'][name]['size'],edition['assets'][name]['offset'])]
        if {member.name for member in selected} != edition['assets'].keys():
            raise GameAssetError('ownership','Native PF6 admitted member set differs.')
        return ArchiveIndex(self.codec_id,tuple(selected),State(digest(raw),ordered))

    @staticmethod
    def _member(source, member, details):
        source.seek(member.state[0])
        raw = need(source,member.size)
        if digest(raw) != details['stock_sha256']:
            raise GameAssetError('source_changed','Native PF6 member differs from the exact stock.')
        return raw

    def read_member(self, source, index, key, output, config):
        edition = scope(config)
        source.seek(0)
        if need(source,3) != b'pf6':
            raise GameAssetError('variant','Only clear PF6 is admitted.')
        member = index.member(key)
        details = scope({'app_id':config['app_id'],'member':member.name},member=True)
        if (index.codec_id != self.codec_id or not isinstance(index.state,State)
                or index.state.index_sha256 != edition['index_sha256']
                or member.state != (details['offset'],details['offset']+details['size'])):
            raise GameAssetError('snapshot','Native PF6 member snapshot differs.')
        source.seek(member.state[0])
        raw = need(source,member.size)
        if digest(raw) != details['stock_sha256']:
            # The normal SDK reopens the rebuilt archive through this method.
            # Only rebuild and recipe source admission require the stock hash.
            if details['kind'] == 'image':
                png_data(raw,details)
            else:
                try:
                    literal(raw,details)
                except FormatError as error:
                    raise GameAssetError('integrity',str(error),member.name) from error
        output.write(raw)

    def rebuild(self, source, index, replacements, output, config):
        edition = scope(config)
        current = self.inspect(source,config)
        if (index != current or index.state != current.state or not isinstance(replacements,Mapping)
                or replacements.keys() - {member.key for member in current.members}):
            raise GameAssetError('snapshot','The exact PF6 source and member scope must be preserved.')
        if stream_hash(source) != edition['stock_sha256']:
            raise GameAssetError('source_changed','Native PF6 archive differs from the exact stock.')
        validated = []
        for member in current.members:
            if member.key not in replacements:
                continue
            details = edition['assets'][member.name]
            old = self._member(source,member,details)
            prepared = replacements[member.key]
            if prepared.seek(0,2) != member.size:
                raise GameAssetError('extent','Native PF6 replacement must keep its exact size.')
            prepared.seek(0)
            new = need(prepared,member.size)
            member_config = dict(config,member=member.name)
            if details['kind'] == 'dialogue':
                try:
                    literal(new,details)
                except FormatError as error:
                    raise GameAssetError('integrity',str(error),member.name) from error
            else:
                codec = FixedPng()
                document = codec.decode(old,member_config)
                if codec.encode(document,{'frame':new},member_config) != new:
                    raise GameAssetError('integrity','Replacement does not match the approved fixed-size PNG encoding.')
            validated.append((member.state[0],new))
        cursor = 0
        source.seek(0)
        for offset,new in validated:
            while cursor < offset:
                chunk = need(source,min(CHUNK,offset-cursor))
                output.write(chunk)
                cursor += len(chunk)
            output.write(new)
            cursor += len(new)
            source.seek(cursor)
        while cursor < edition['size']:
            chunk = need(source,min(CHUNK,edition['size']-cursor))
            output.write(chunk)
            cursor += len(chunk)
