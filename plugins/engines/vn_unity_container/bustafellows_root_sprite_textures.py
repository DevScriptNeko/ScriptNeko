# SPDX-License-Identifier: GPL-3.0-only
"""Exact-palette texture projections for the BUSTAFELLOWS Unity 2022 root bundle."""

from .bustafellows_textures import BustafellowsRootTextures, BustafellowsRootWriter
from .corpse_factory_texture import CorpseFactoryBc1, CorpseFactoryBc3, CorpseFactoryBc7, CorpseFactoryTextureLayout
from .texture_package import SerializedTexturePackageCodec


UNITY = '2022.3.32f1'


class BustafellowsRootBlockLayout(CorpseFactoryTextureLayout):
    unity_version = UNITY


class BustafellowsRootBlockProjection(BustafellowsRootBlockLayout, SerializedTexturePackageCodec):
    pass


class BustafellowsRootBlockWriter(BustafellowsRootBlockLayout, BustafellowsRootWriter):
    pass


class BustafellowsRootSpriteTextures(BustafellowsRootTextures):
    codec_id = 'vn_unity_container:bustafellows-root-sprite-textures'
    variant = 'bustafellows-unity2022-raw-bc1-bc3-bc7-root-v1'
    projection_type = BustafellowsRootBlockProjection
    writer_type = BustafellowsRootBlockWriter


class BustafellowsRootBc1(BustafellowsRootBlockLayout, CorpseFactoryBc1):
    codec_id = 'vn_unity_container:bustafellows-root-bc1'
    variant = 'bustafellows-unity2022-bc1-palette-v1'


class BustafellowsRootBc3(BustafellowsRootBlockLayout, CorpseFactoryBc3):
    codec_id = 'vn_unity_container:bustafellows-root-bc3'
    variant = 'bustafellows-unity2022-bc3-palette-v1'


class BustafellowsRootBc7(BustafellowsRootBlockLayout, CorpseFactoryBc7):
    codec_id = 'vn_unity_container:bustafellows-root-bc7'
    variant = 'bustafellows-unity2022-bc7-exact-v1'

# SPDX-License-Identifier: GPL-3.0-only
"""One opt-in Unity 2022 root layout. R8 uses the existing ScriptNeko red-channel view convention."""
from dataclasses import replace
from struct import pack_into
from collections.abc import Mapping
from scriptneko.sdk import GameAssetError,ImageDocument,decode_png_rgba,encode_rgba_png
from .texture import Reader,string,describe,RawTextureCodec,VARIANT as RAW
from .snapshot import same
from .texture_package import SerializedTexturePackageCodec
from .bustafellows_textures import BustafellowsRootTextures,BustafellowsRootWriter


VARIANT='bustafellows-unity2022-native-red-channel-v1'
ALPHA='bustafellows-unity2022-inline-alpha-v1'

def fail(message):
    raise GameAssetError('variant',message)

def carrier(raw):
    if type(raw) is not bytes or not 16<=len(raw)<=1024**2:
        fail('Expected a bounded Unity R8 texture')
    r=Reader(raw,0)
    string(r)
    r.take(4)
    r.boolean()
    r.boolean()
    r.align()
    r.take(16)
    position=r.pos
    if r.number('i')!=63:
        fail('Use a native red-channel texture')
    out=bytearray(raw)
    pack_into('<i',out,position,1)
    return bytes(out),position

class ExtendedLayout(BustafellowsRootBlockLayout):
    @classmethod
    def describe_texture(cls,prefix,unity_version,size):
        try:
            return super().describe_texture(prefix,unity_version,size)
        except GameAssetError:
            if unity_version!=UNITY:
                raise
            patched,_=carrier(prefix)
            layout=describe(patched,unity_version,size)
            if (layout.width,layout.height) not in ((799,600),(800,600)) or layout.mip_count!=1:
                fail('Unexpected R8 transition mask geometry')
            return replace(layout,native_format=63,prefix=prefix[:len(layout.prefix)])

    def inline_tail(self,source,offset,count):
        if count==16:
            tail=self.serialized.read(source,offset,count)
            return tail if tail==bytes(16) else None
        return super().inline_tail(source,offset,count)

    @staticmethod
    def member_name(name,layout):
        if layout.native_format==63:
            return name.removesuffix('.texture2d')+'.r8.texture2d'
        if layout.native_format==1 and not layout.stream_path and (layout.width,layout.height)==(64,64):
            return name.removesuffix('.texture2d')+'.alpha8.texture2d'
        return BustafellowsRootBlockLayout.member_name(name,layout)

class AtlasProjection(ExtendedLayout,SerializedTexturePackageCodec):pass
class AtlasWriter(ExtendedLayout,BustafellowsRootWriter):pass
class BustafellowsAtlas(BustafellowsRootTextures):
    codec_id='vn_unity_container:bustafellows-all-atlases'
    variant='bustafellows-exact-unity2022-atlases-v1'
    projection_type=AtlasProjection
    writer_type=AtlasWriter

class BustafellowsAlpha:
    codec_id='vn_unity_container:bustafellows-root-alpha8'
    api_version=1
    version='1.0.0'
    can_write=True
    parallel_decode=True
    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!={'variant':ALPHA}:
            fail('Use the exact inline Alpha8 layout')
    def decode(self,raw,config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw)!=4248 or raw[-16:]!=bytes(16):
            fail('Expected a 64 by 64 Alpha8 texture with an empty stream descriptor')
        inner=RawTextureCodec().decode(raw[:-16],{'variant':RAW,'unity_version':UNITY})
        layout=inner.state.layout
        if (layout.native_format,layout.width,layout.height,layout.mip_count)!=(1,64,64,1):
            fail('Unexpected Alpha8 geometry')
        return ImageDocument(self.codec_id,raw,inner.frames,inner)
    def encode(self,document,replacements,config):
        if type(document) is not ImageDocument or not isinstance(replacements,Mapping):
            fail('Use a captured Alpha8 texture')
        baseline=self.decode(document.raw,config)
        if not same(document,baseline):
            fail('Changed Alpha8 snapshot')
        return RawTextureCodec().encode(baseline.state,replacements,{'variant':RAW,'unity_version':UNITY})+bytes(16)

class BustafellowsR8Image:
 api_version=1;version='1.0.0';can_write=True;parallel_decode=True
 codec_id='vn_unity_container:bustafellows-root-r8'
 @staticmethod
 def validate_config(config):
  if not isinstance(config,Mapping) or dict(config)!={'variant':VARIANT}:fail('Select the exact Bustafellows native R8 view')
 def decode(self,raw,config):
  self.validate_config(config);patched,position=carrier(raw);codec=RawTextureCodec();inner=codec.decode(patched,{'variant':RAW,'unity_version':UNITY});frames=[]
  for frame in inner.frames:
   w,h,pixels=decode_png_rgba(frame.png);out=bytearray()
   for i in range(3,len(pixels),4):v=pixels[i];out.extend((v,v,v,255))
   frames.append(replace(frame,png=encode_rgba_png(w,h,bytes(out))))
  return ImageDocument(self.codec_id,raw,tuple(frames),(inner,position))
 def encode(self,document,replacements,config):
  self.validate_config(config)
  if type(document)is not ImageDocument or not isinstance(replacements,Mapping):fail('Expected the original R8 texture snapshot')
  baseline=self.decode(document.raw,config)
  if not same(document,baseline):fail('R8 texture snapshot changed')
  known={f.frame_id:f for f in baseline.frames};converted={}
  for key,png in replacements.items():
   if key not in known:fail('Unknown R8 mip view')
   w,h,pixels=decode_png_rgba(png);frame=known[key]
   if (w,h)!=(frame.width,frame.height):fail('Preserve native R8 view dimensions')
   out=bytearray()
   for i in range(0,len(pixels),4):
    red,green,blue,alpha=pixels[i:i+4]
    if red!=green or red!=blue or alpha!=255:fail('R8 views require opaque grayscale PNG values')
    out.extend((255,255,255,red))
   converted[key]=encode_rgba_png(w,h,bytes(out))
  inner,position=baseline.state;codec=RawTextureCodec();result=bytearray(codec.encode(inner,converted,{'variant':RAW,'unity_version':UNITY}));pack_into('<i',result,position,63);result=bytes(result)
  fresh=self.decode(result,config)
  for frame in fresh.frames:
   expected=replacements.get(frame.frame_id,known[frame.frame_id].png)
   if decode_png_rgba(frame.png)!=decode_png_rgba(expected):fail('Native R8 edit changed selected or unselected pixels')
  return result

# SPDX-License-Identifier: GPL-3.0-only
"""Exact local Unity phone message records, with fixed route and sender metadata."""
from hashlib import sha256
from struct import pack,unpack_from
from unicodedata import category
from scriptneko.sdk import ArchiveIndex,ArchiveMember,Document,FormatError,Unit
from .coffee2_stream_package import TextRecord
PHONE='vn_unity_container:bustafellows-phone-messages'
SCHEMA='bustafellows-exact-phone-database-v1'
MESSAGE='class-114/path-p431.object'
BOUND=256*1024
# High nibble selects the source side, low nibble the icon. Pinned to
# the exact ordered key list below. An icon does not establish a name.
ROLES=bytes.fromhex(
    '140014110011130013131a001a00171616180018001800001a001a001511151413121211111514001400130213151512150719'
    '0b0b0b1c0b1c0b1c0b0b0b0b1c0b1c0b1c0b0b0b1c')
def require(test):
    if not test:raise FormatError('variant','Unexpected native phone database or invalid phone message')
def field(value):
    data=value.encode('utf8')
    return pack('<I',len(data))+data+bytes(-len(data)%4)
def entries(raw):
    require(type(raw) is bytes and 64<=len(raw)<=BOUND and sha256(raw[:64]).hexdigest()=='013a8d872b9697a660a764b05c0ae1f6eb95a76a22281dee937dfb4f455775f8')
    pos=64
    def read():
        nonlocal pos
        require(pos+4<=len(raw))
        n,=unpack_from('<I',raw,pos)
        require(0<n<=3072 and pos+4+n<=len(raw))
        try:value=raw[pos+4:pos+4+n].decode('utf8')
        except UnicodeDecodeError as error:raise FormatError('encoding','Invalid phone UTF-8') from error
        data=field(value)
        require(raw[pos:pos+len(data)]==data)
        pos+=len(data)
        return value
    out=[]
    for _ in range(72):
        key,value=read(),read()
        require(value.strip() and all(c in '\r\n' or (not category(c).startswith('C') and c not in '<>') for c in value))
        out.append((key,value))
    require(pos==len(raw) and sha256(b''.join(k.encode()+b'\0' for k,v in out)).hexdigest()=='14e0ccf61481291ca49ed739678e58077e55a0327a6dc0c8747a54856f1f1667')
    return tuple(out)
def breaks(value):
    return ''.join(c for c in value if c in '\r\n')
class PhoneFormat:
    api_version=1
    format_id=PHONE
    version='1.0.0'
    @staticmethod
    def validate_config(config):
        require(isinstance(config,Mapping) and dict(config)=={'variant':SCHEMA})
    def parse(self,raw,config):
        self.validate_config(config)
        parsed=entries(raw)
        units=tuple(Unit(f'phone-{i:03d}',value,speaker=f'Phone icon {role%16:02d} / '+('left' if role>=16 else 'right'),order=i)
                    for i,((_,value),role) in enumerate(zip(parsed,ROLES,strict=True)))
        return Document(PHONE,raw,units,parsed)
    def render(self,document,translations,config):
        require(type(document) is Document and isinstance(translations,Mapping) and len(translations)<=72)
        baseline=self.parse(document.raw,config)
        require(same(baseline,document))
        edits=dict(translations)
        require(edits.keys()<={u.key for u in baseline.units})
        chunks=[document.raw[:64]]
        for unit,(key,source) in zip(baseline.units,baseline.state):
            value=edits.get(unit.key,source)
            require(type(value) is str and len(value)<=3072 and breaks(value)==breaks(source)
                    and not any(category(c)=='Cs' for c in value))
            chunks.extend((field(key),field(value)))
        result=b''.join(chunks)
        entries(result)
        return result

class PhonePackage(AtlasWriter):
    def inspect(self,sources,config,*,context):
        index=super().inspect(sources,config,context=context)
        asset=config['asset_file']
        if asset!='sharedassets0.assets':return index
        native=index.state.asset_index
        match=[m for m in native.members if m.name==MESSAGE]
        if len(match)!=1 or match[0].size>BOUND:fail('Missing native phone database')
        obj=match[0]
        offset=native.state.data_offset+obj.state.relative_offset
        try:entries(self.serialized.read(sources[asset],offset,obj.size))
        except FormatError as error:raise GameAssetError('variant','Invalid native phone database') from error
        item=ArchiveMember(obj.key,obj.name,obj.size,TextRecord(asset,offset,b'',b''))
        return ArchiveIndex(self.codec_id,index.members+(item,),index.state)
    def max_text_replacement_size(self,entry):return BOUND
    def validate_text_replacement(self,entry,original,raw):
        try:
            before,after=entries(original),entries(raw)
            require(all(k==j and breaks(x)==breaks(y) for (k,x),(j,y) in zip(before,after,strict=True)))
        except FormatError as error:raise GameAssetError('metadata','Changed reserved phone metadata') from error

class PhoneAtlas(BustafellowsAtlas):
    codec_id='vn_unity_container:bustafellows-atlases-and-phone'
    variant='bustafellows-exact-unity2022-atlases-and-phone-v1'
    def __init__(self,cancellation=None):
        super().__init__(cancellation)
        # Extend only this codec's private, typed proof schema. All fields
        # of the message record must match on cold and cached readback.
        self._proof_schema[TextRecord]=(14,('asset_file','offset','prefix','bom','envelope'))
    projection_type=PhonePackage
    writer_type=PhonePackage
    def inspect(self,source,config):
        index=super().inspect(source,config)
        if sum(m.name.endswith('/'+MESSAGE) for m in index.members)!=1:
            fail('The native phone database is required')
        return index

