# SPDX-License-Identifier: GPL-3.0-only
"""Decode and rebuild the exact unsigned Clockwork launcher resource projection."""

from collections.abc import Mapping
from hashlib import sha256
from struct import Struct, pack_into, unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit
from .lucy_pe_resources import checksum

from . import clockwork_icon


ARCHIVE = 'vn_nknoevl_extra:clockwork-shell-pe'
FORMAT = 'vn_nknoevl_extra:clockwork-shell-edit-dialog'
VARIANT = 'clockwork-steam-unsigned-launcher-resources-v1'
TEXT_VARIANT = 'clockwork-edit-dialog-static-ui-v1'
EDIT = 'DIALOG/EDIT/1024'
FILE = 'leylinelauncher.exe'
STOCK = 'acbe93a1ace5dec31b271159cb8ccae3ce10ca48c42602b3fe71a1a97937a453'
SIZE = 488960
CHECKSUM = 216
SHELL_MASK = '29a2f0e51b8eaba7eef33be6927fe3d99578cdf1a98297fc9c34c1dedfcf3ddf'
DIALOG_SHAPE = 'f15f5897f7b13bc0e806e519aa450cd260d9936585145e00b2d412a6dada837c'
TABLE = (
    ('ICON/1/1024',408836,744),('ICON/2/1024',409580,296),('ICON/3/1024',409876,3752),
    ('ICON/4/1024',413628,2216),('ICON/5/1024',415844,1384),('ICON/6/1024',417228,53912),
    ('ICON/7/1024',471140,9640),('ICON/8/1024',480780,4264),('ICON/9/1024',485044,1128),
    (EDIT,486172,246),
)
HEAD = Struct('<HHIIIHhhhh')
CONTROL = Struct('<IIIhhhhI')
ALLOWED = {'title','control-1','control-2'}


def require(valid,code,message):
    if not valid:
        raise FormatError(code,message)


def word(raw,cursor):
    require(cursor+2<=len(raw),'bounds','Clockwork dialog value ends prematurely')
    return unpack_from('<H',raw,cursor)[0]


def string(raw,start,*,ordinal=False):
    initial=word(raw,start)
    if ordinal and initial==0xffff:
        return word(raw,start+2),start+4
    cursor=start
    while word(raw,cursor):
        cursor += 2
    try:
        return raw[start:cursor].decode('utf-16le'),cursor+2
    except UnicodeDecodeError as error:
        raise FormatError('encoding','Clockwork UI expects valid UTF-16') from error


def caption(raw,start):
    value,end=string(raw,start)
    require(type(value) is str and not any(ord(char)<32 for char in value),'text','Clockwork caption contains a control character')
    return value,end


def capture_dialog(raw):
    require(type(raw) is bytes and len(raw)==TABLE[-1][2],'bounds','Expected the exact Clockwork EDIT resource slot')
    version,marker,_,_,style,count,*_=HEAD.unpack_from(raw)
    require((version,marker,count)==(1,0xffff,4) and style&64,'variant','Clockwork EDIT template has changed')
    _,cursor=string(raw,HEAD.size,ordinal=True)
    _,cursor=string(raw,cursor,ordinal=True)
    prefix=raw[:cursor]
    title,cursor=caption(raw,cursor)
    font_at=cursor
    _,cursor=string(raw,cursor+6)
    font=raw[font_at:cursor]
    controls=[]
    for _ in range(count):
        bound=(cursor+3)&~3
        require(bound+CONTROL.size<=len(raw) and not any(raw[cursor:bound]),'layout','Clockwork control alignment differs')
        *_,identifier=CONTROL.unpack_from(raw,bound)
        _,cursor=string(raw,bound+CONTROL.size,ordinal=True)
        header=raw[bound:cursor]
        value,cursor=caption(raw,cursor)
        require(word(raw,cursor)==0,'control','Clockwork control carries unknown initialization bytes')
        cursor+=2
        controls.append((identifier,header,value))
    require(not any(raw[cursor:]) and tuple(row[0] for row in controls)==(1,2,1008,1009),
            'layout','Clockwork EDIT tail or control IDs differ')
    return prefix,title,font,controls


def fingerprint(template):
    prefix,_,font,controls=template
    shape=(prefix,font,*(row[1] for row in controls),*(row[2].encode('utf-16le') for row in controls if row[0] not in (1,2)))
    return sha256(b''.join(len(part).to_bytes(2,'little')+part for part in shape)).hexdigest()


def normalized_dialog(raw):
    result=capture_dialog(raw)
    require(fingerprint(result)==DIALOG_SHAPE,'layout','Clockwork dialog styles, control IDs, or dynamic labels changed')
    checked_text(result[1])
    for _, _, caption_value in result[3][:2]:
        checked_text(caption_value)
    return result


def checked_text(value):
    try:
        count=len(value.encode('utf-16le'))//2 if isinstance(value,str) else 0
    except UnicodeEncodeError as error:
        raise FormatError('text','Clockwork labels require valid Unicode') from error
    require(0<count<=32 and value.strip() and not any(ord(char)<32 or ord(char)==0x7f for char in value),
            'text','Clockwork labels require a visible single line up to 32 UTF-16 units')
    return value.encode('utf-16le')+bytes(2)


class ClockworkEditDialog:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT

    @staticmethod
    def validate_config(config):
        require(isinstance(config,Mapping) and dict(config)=={'variant':TEXT_VARIANT},
                'config','Choose the exact Clockwork launcher text recipe')

    def parse(self,raw,config):
        self.validate_config(config)
        _,title,_,controls=normalized_dialog(raw)
        units=[Unit('title',title,order=0)]
        units.extend(Unit(f'control-{key}',value,order=order) for order,(key,_,value) in enumerate(controls[:2],1))
        return Document(FORMAT,raw,tuple(units),None)

    def render(self,document,translations,config):
        require(type(document) is Document and self.parse(document.raw,config)==document
                and isinstance(translations,Mapping) and translations.keys()<=ALLOWED,
                'snapshot','Clockwork translations must bind the original launcher labels')
        if not translations or all(translations.get(unit.key,unit.source)==unit.source for unit in document.units):
            return document.raw
        prefix,title,font,controls=normalized_dialog(document.raw)
        out=bytearray(prefix)
        out.extend(checked_text(translations.get('title',title)))
        out.extend(font)
        for key,header,value in controls:
            out.extend(bytes(-len(out)%4))
            out.extend(header)
            out.extend(checked_text(translations.get(f'control-{key}',value)) if key in (1,2)
                       else value.encode('utf-16le')+bytes(2))
            out.extend(bytes(2))
        require(len(out)<=len(document.raw),'limit','Translations exceed the fixed Clockwork dialog slot')
        out.extend(bytes(len(document.raw)-len(out)))
        result=bytes(out)
        expected={unit.key:translations.get(unit.key,unit.source) for unit in document.units}
        require({unit.key:unit.source for unit in self.parse(result,config).units}==expected,
                'verify','Clockwork dialog changes failed fresh readback')
        return result

    def validate_native_replacement(self,candidate,canonical,config):
        self.validate_config(config)
        require(type(candidate) is bytes and candidate==canonical,
                'document_integrity','Use the canonical Clockwork text projection')


def validate_shell(raw):
    if type(raw) is not bytes or len(raw)!=SIZE:
        raise GameAssetError('lineage','Expected the exact unsigned Clockwork launcher size')
    if sha256(raw).hexdigest()!=STOCK:
        protected=bytearray(raw)
        protected[CHECKSUM:CHECKSUM+4]=bytes(4)
        first,last=TABLE[0][1],TABLE[-1][1]+TABLE[-1][2]
        protected[first:last]=bytes(last-first)
        if sha256(protected).hexdigest()!=SHELL_MASK or unpack_from('<I',raw,CHECKSUM)[0]!=checksum(raw,CHECKSUM):
            raise GameAssetError('lineage','Clockwork modification crosses the qualified unsigned resource boundary')
    try:
        start,size=TABLE[-1][1:]
        normalized_dialog(raw[start:start+size])
    except FormatError as error:
        raise GameAssetError('resource','Malformed Clockwork EDIT template') from error


class ClockworkShellArchive:
    api_version = 1
    codec_id = ARCHIVE
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!={'variant':VARIANT}:
            raise GameAssetError('config','Choose the exact Clockwork launcher resource capture')

    def bytes_at(self,source,config):
        self.validate_config(config)
        at=source.tell()
        source.seek(0)
        raw=source.read(SIZE+1)
        source.seek(at)
        validate_shell(raw)
        return raw

    def inspect(self,source,config):
        raw=self.bytes_at(source,config)
        return ArchiveIndex(self.codec_id,tuple(ArchiveMember(f'item-{number}',name,size)
                                                for number,(name,_,size) in enumerate(TABLE)),sha256(raw).hexdigest())

    def captured(self,source,index,config):
        raw=self.bytes_at(source,config)
        if type(index) is not ArchiveIndex or index.codec_id!=ARCHIVE or index.state!=sha256(raw).hexdigest():
            raise GameAssetError('snapshot','Clockwork launcher snapshot differs')
        return raw

    @staticmethod
    def extent(key):
        for number,record in enumerate(TABLE):
            if key==f'item-{number}':
                return record
        raise GameAssetError('member','Unknown Clockwork launcher resource')

    def read_member(self,source,index,key,output,config):
        raw=self.captured(source,index,config)
        _,start,size=self.extent(key)
        output.write(raw[start:start+size])

    def rebuild(self,source,index,replacements,output,config):
        raw=self.captured(source,index,config)
        if not isinstance(replacements,Mapping) or len(replacements)>len(TABLE) or output.tell()!=0 or source is output:
            raise GameAssetError('contract','Choose bounded Clockwork resources and an independent output')
        after=bytearray(raw)
        for key,stream in replacements.items():
            name,start,size=self.extent(key)
            if stream is source or stream is output:
                raise GameAssetError('contract','Clockwork resource streams must be independent')
            stream.seek(0)
            payload=stream.read(size+1)
            if len(payload)!=size:
                raise GameAssetError('bounds','Clockwork resource must retain its native span')
            if name=='ICON/6/1024':
                clockwork_icon.packed(payload)
            elif name.startswith('ICON/'):
                prior=raw[start:start+size]
                depth=unpack_from('<H',prior,14)[0]
                width=unpack_from('<I',prior,4)[0]
                palette=4*(1<<depth) if depth in (4,8) else 0
                mask=((width+31)//32)*4*width
                if prior[:40+palette]!=payload[:40+palette] or prior[-mask:]!=payload[-mask:]:
                    raise GameAssetError('resource','Keep the native icon dimensions, palette and mask')
            after[start:start+size]=payload
        if after!=raw:
            pack_into('<I',after,CHECKSUM,checksum(after,CHECKSUM))
        validate_shell(bytes(after))
        if self.captured(source,index,config)!=raw:
            raise GameAssetError('snapshot','Clockwork launcher changed during rebuild')
        output.write(after)
