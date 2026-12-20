# SPDX-License-Identifier: GPL-3.0-only
"""Bound the exact config.exe resources and keep their original PE checksum valid."""

from binascii import crc32
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
from struct import pack, unpack_from

from PIL import Image

from plugins.vn_gamemaker_txtr.prefix_wire import SIGNATURE
from plugins.vn_nknoevl_extra.indexed_pe_icon import PIXEL_START, parse as indexed
from plugins.vn_nknoevl_extra.lucy_pe_resources import checksum, read_all
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from . import dialogue


OWNER='profile_ephemeral_config_exact'
PROVIDER='vn_ephemeral_config_exact'
PROFILE=(f'{OWNER}:windows-886730-standalone-settings', '1.0.0')
FILENAME='config.exe'
STOCK='e16dd8d1e7881ca4564f24f6ed1ed4bffb34fd245bd61f334c64698a164152e0'
IMMUTABLE='b2ed08b0e507a3f1cf10108c72bea431aa4f4ccefb9b1b2f4c214024f2398749'
SIZE=627200
CHECKSUM_AT=336
CHECKSUM=676810
PNG_AT=487884
PNG_SIZE=128734
PNG_PREFIX=123
PNG_HEADER='13038282d72c54a547f0b8b31ce8aeb0e922c08ceea7c1f022153c0de7b6cc67'
PNG_END=b'\0\0\0\0IEND\xaeB`\x82'
PAD=b'snPc'
VARIANT='ephemeral-exact-config-resources-v1'
RGB_VARIANT='ephemeral-fixed-rgb-resource-v1'
LANGS=(10,1028,1033)
DIALOG_SLOTS=(
    (616620,178),(616800,152),(616952,168),(617120,622),(617744,440),(618184,556),
    (618740,1102),(619844,996),(620840,1060),(621900,1286),(623188,1172),(624360,1244),
)
GRAPHICS=(('bitmap/VISUAL.dib',56824,425922),('icon/16.dib',482748,1384),('icon/48.dib',484132,3752),('icon/256.png',PNG_AT,PNG_SIZE))
MEMBERS=GRAPHICS+tuple((f'dialog/{page}/{lang}.dlg',offset,size) for (page,lang),(offset,size) in zip(
    ((page,lang) for page in range(100,104) for lang in LANGS),DIALOG_SLOTS,strict=True))


def sha(raw):
    return sha256(raw).hexdigest()


def require(condition,code='edition',message='Unexpected settings executable or resource layout'):
    if not condition:
        raise GameAssetError(code,message)


def chunks(raw):
    require(raw.startswith(SIGNATURE),'image')
    position=8
    while position<len(raw):
        require(position+12<=len(raw),'bounds')
        size,kind=unpack_from('>I4s',raw,position)
        end=position+size+12
        require(end<=len(raw) and crc32(raw[position+4:end-4])==unpack_from('>I',raw,end-4)[0],'image')
        yield kind,position,end
        position=end


def png_pixels(raw):
    require(len(raw)==PNG_SIZE and sha(raw[:PNG_PREFIX])==PNG_HEADER and raw.endswith(PNG_END),'image')
    data=list(chunks(raw))
    require([kind for kind,_,_ in data[:5]]==[b'IHDR',b'tIME',b'tEXt',b'tpNG',b'gAMA']
            and all(kind==b'IDAT' for kind,_,_ in data[5:-2]) and data[-2][0] in (b'IDAT',PAD),'image')
    if data[-2][0]==PAD:
        _,a,b=data[-2]
        require(b-a>=16 and not any(raw[a+8:b-8]),'image','Unexpected config PNG padding data')
    width,height,pixels=decode_png_rgba(raw)
    require((width,height)==(256,256) and pixels[3::4]==b'\xff'*65536,'geometry')
    return pixels


def bitmap_pixels(raw):
    require(len(raw)==425922 and unpack_from('<IiiHHI',raw)==(40,420,338,1,24,0),'image')
    with Image.open(BytesIO(pack('<2sIHHI',b'BM',len(raw)+14,0,0,54)+raw)) as im:
        require(im.mode=='RGB' and im.size==(420,338),'image')
        return im.convert('RGBA').tobytes()


def colour_bytes(pixels):
    return b''.join(pixels[i:i+3] for i in range(0,len(pixels),4))


def png_budgets(stock,pixels):
    for level in (9,8,7,6):
        encoded=BytesIO()
        with Image.frombytes('RGB',(256,256),colour_bytes(pixels)) as image:
            image.save(encoded,'PNG',compress_level=level)
        data=encoded.getvalue()
        prefix=stock[:PNG_PREFIX]+b''.join(data[a:b] for tag,a,b in chunks(data) if tag==b'IDAT')
        remaining=PNG_SIZE-len(prefix)-len(PNG_END)
        if remaining>=16:
            yield prefix,remaining


def pe_sum(data,absolute):
    return sum(value<<(8*((absolute+i)&1)) for i,value in enumerate(data))


def pack_png(stock,pixels,needed_sum=None):
    """Use a standard ancillary pad. Its last word pair balances the PE sum."""
    for prefix,remaining in png_budgets(stock,pixels):
        zeros=bytes(remaining-16)
        head=pack('>I',len(zeros)+4)+PAD
        marker=prefix+head+zeros
        offset=PNG_AT+len(marker)
        needed=None if needed_sum is None else (needed_sum-pe_sum(marker,PNG_AT)-pe_sum(PNG_END,offset+8))%65535
        seed=crc32(PAD+zeros)
        for value in range(1_048_576):
            tuning=pack('<I',value)
            check=pack('>I',crc32(tuning,seed))
            if needed is None or (pe_sum(tuning,offset)+pe_sum(check,offset+4))%65535==needed:
                result=marker+tuning+check+PNG_END
                require(png_pixels(result)==pixels,'verify','Edited config PNG pixel readback differs')
                return result
    raise GameAssetError('limit','The selected config PNG cannot fit its existing slot and preserve the original PE checksum')


def ranges(raw):
    require(len(raw)==SIZE)
    before=0
    evidence=sha256()
    result=[]
    for _,offset,size in MEMBERS:
        if offset>before:
            result.append((before,before,offset-before))
        evidence.update(raw[before:offset])
        before=offset+size
    result.append((before,before,SIZE-before))
    evidence.update(raw[before:])
    require(evidence.hexdigest()==IMMUTABLE,'edition','Bytes outside the exact settings resources changed')
    require(checksum(raw,CHECKSUM_AT)==CHECKSUM,'verify','The selected settings resource edits cannot preserve the stock PE checksum')
    return result


def check_member(name,old,new):
    require(len(new)==len(old),'geometry')
    if name.startswith('dialog/'):
        page=int(name.split('/')[1])
        require(dialogue.protected(dialogue.parse(old,page))==dialogue.protected(dialogue.parse(new,page)),
                'edition','A protected settings field changed')
    elif name.startswith('bitmap/'):
        require(old[:40]==new[:40] and old[-2:]==new[-2:],'edition','The settings bitmap metadata changed')
        bitmap_pixels(new)
    elif name.endswith('.png'):
        require(old[:PNG_PREFIX]==new[:PNG_PREFIX],'edition','The original clear GLD3 PNG metadata changed')
        png_pixels(new)
    else:
        original=indexed(old)
        end=PIXEL_START+original.width*original.stride
        require(old[:PIXEL_START]==new[:PIXEL_START] and old[end:]==new[end:],'edition','Icon palette or transparency changed')
        indexed(new)


class ConfigArchive:
    codec_id=f'{PROVIDER}:config-pe-fixed-resources'
    api_version=1
    version='1.0.0'
    can_write=True

    @staticmethod
    def validate_config(config):
        require(isinstance(config,Mapping) and dict(config)=={'variant':VARIANT},'config')

    def snapshot(self,raw,config):
        self.validate_config(config)
        ranges(raw)
        return ArchiveIndex(self.codec_id,tuple(ArchiveMember(f'resource-{i}',name,size,(offset,size))
              for i,(name,offset,size) in enumerate(MEMBERS)),sha(raw))

    def inspect(self,source,config):
        return self.snapshot(read_all(source),config)

    def read_member(self,source,index,key,output,config):
        raw=read_all(source)
        require(self.snapshot(raw,config)==index and output.tell()==0,'snapshot')
        row,= (member for member in index.members if member.key==key)
        offset,size=row.state
        payload=raw[offset:offset+size]
        if row.name=='icon/256.png':
            # The editor compares members byte-for-byte. The canonical PNG
            # member view excludes file-level checksum padding differences.
            payload=pack_png(payload,png_pixels(payload))
        output.write(payload)

    def rebuild(self,source,index,replacements,output,config):
        raw=read_all(source)
        require(sha(raw)==STOCK and self.snapshot(raw,config)==index and output.tell()==0,'edition','Use the unmodified stock configuration utility')
        require(isinstance(replacements,Mapping) and set(replacements)<=set(member.key for member in index.members),'snapshot')
        revised=bytearray(raw)
        for member in index.members:
            if member.key not in replacements:
                continue
            offset,size=member.state
            replacement=replacements[member.key]
            prior=replacement.tell()
            replacement.seek(0)
            new=replacement.read(size+1)
            replacement.seek(prior)
            check_member(member.name,raw[offset:offset+size],new)
            revised[offset:offset+size]=new
        if checksum(revised,CHECKSUM_AT)!=CHECKSUM:
            # The PNG's only extra change is encoder padding; preserve the approved pixels.
            current=bytes(revised[PNG_AT:PNG_AT+PNG_SIZE])
            desired=(pe_sum(raw,0)-pe_sum(revised[:PNG_AT],0)-pe_sum(revised[PNG_AT+PNG_SIZE:],PNG_AT+PNG_SIZE))%65535
            revised[PNG_AT:PNG_AT+PNG_SIZE]=pack_png(current,png_pixels(current),desired)
        ranges(revised)
        output.write(revised)


class ConfigRGB:
    codec_id=f'{PROVIDER}:fixed-rgb-image'
    api_version=1
    version='1.0.0'
    can_write=True

    @staticmethod
    def validate_config(config):
        require(isinstance(config,Mapping) and set(config)=={'variant','format'} and config['variant']==RGB_VARIANT
                and config['format'] in ('bitmap','png'),'config')

    def decode(self,raw,config):
        self.validate_config(config)
        png=config['format']=='png'
        width,height=(256,256) if png else (420,338)
        rgba=png_pixels(raw) if png else bitmap_pixels(raw)
        return ImageDocument(self.codec_id,raw,(ImageFrame('frame',encode_rgba_png(width,height,rgba),width,height),),rgba)

    def encode(self,doc,replacements,config):
        require(self.decode(doc.raw,config)==doc and isinstance(replacements,Mapping) and not set(replacements)-{'frame'},'snapshot')
        if 'frame' not in replacements:
            return doc.raw
        width,height,pixels=decode_png_rgba(replacements['frame'])
        frame,=doc.frames
        require((width,height)==(frame.width,frame.height) and pixels[3::4]==doc.state[3::4],'geometry','Keep the config image geometry and opaque alpha')
        if pixels==doc.state:
            return doc.raw
        if config['format']=='png':
            return pack_png(doc.raw,pixels)
        bgr=bytes(group for i in range(0,len(pixels),4) for group in (pixels[i+2],pixels[i+1],pixels[i]))
        stride=width*3
        revised=doc.raw[:40]+b''.join(bgr[row*stride:(row+1)*stride] for row in reversed(range(height)))+doc.raw[-2:]
        require(bitmap_pixels(revised)==pixels,'verify','Edited config bitmap pixel readback differs')
        return revised


def setup(context):
    context.register_archive_codec(ConfigArchive())
    context.register_image_codec(ConfigRGB())
    context.register_format(dialogue.ConfigDialogue())
