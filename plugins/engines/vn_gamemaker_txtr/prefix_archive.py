# SPDX-License-Identifier: GPL-3.0-only
"""Independent explicit FORM/TXTR12 transport with fixed PNG-prefix replacements.

Host streams only. No executable, path discovery, licensing/checksum repair,
resource relocation, sprite semantics, CODE/STRG interpretation or sidecars.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import os
import struct
import tempfile

from scriptneko.sdk import ArchiveIndex,ArchiveMember,GameAssetError
from .prefix_image import FixedPrefixPNG,VARIANT as IMAGE_VARIANT
from .prefix_wire import MAX_PNG,fields,mapping,png_info,require

VARIANT='form-gen8-17-declared2-txtr12-rgba8-fixed-prefix-v1'
CODEC_ID='vn_gamemaker_txtr:form-txtr12'
VARIANT8='form-gen8-15-declared1-0-0-505-txtr8-rgba8-fixed-prefix-v1'
CODEC_ID8='vn_gamemaker_txtr:form-txtr8'
MAX_FILE=1024**3
MAX_TEXTURES=70
CHUNK=65536


@dataclass(frozen=True)
class _Record:
    start:int
    size:int
    width:int
    height:int
    slot_end:int
    digest:str


@dataclass(frozen=True)
class _IndexBound:
    size:int
    digest:str
    records:tuple
    chunks:tuple


def configuration(config,variant=VARIANT):
    value=dict(mapping(config,1))
    require(set(value)=={'variant'} and type(value['variant']) is str and value['variant']==variant,
        'config','Select the exact fixed-prefix archive variant')
    return variant


def _digest(value):
    return type(value) is str and len(value)==64 and all(char in '0123456789abcdef' for char in value)


def record_facts(record):
    start,size,width,height,end,digest=fields(record,_Record,('start','size','width','height','slot_end','digest'))
    require(all(type(value) is int for value in (start,size,width,height,end)) and 8<=start<end<=MAX_FILE
        and 57<=size<=MAX_PNG and start+size<=end and 0<width<=4096 and 0<height<=4096 and _digest(digest))
    return (start,size,width,height,end,digest)


def index_facts(index,codec_id=CODEC_ID):
    identity,members,state,api,lookup=fields(index,ArchiveIndex,('codec_id','members','state','api_version','_members_by_key'))
    require(type(identity) is str and identity==codec_id and type(api) is int and api==1)
    require(type(members) is tuple and 2<=len(members)<=MAX_TEXTURES)
    size,digest,records,chunks=fields(state,_IndexBound,('size','digest','records','chunks'))
    require(type(size) is int and 16<=size<=MAX_FILE and _digest(digest) and type(records) is tuple
        and len(records)==len(members) and type(chunks) is tuple and 1<=len(chunks)<=512)
    frozen_records=tuple(record_facts(record) for record in records)
    frozen_members=[]
    for ordinal,(member,record) in enumerate(zip(members,records)):
        key,name,length,supplied=fields(member,ArchiveMember,('key','name','size','state'))
        require(type(key) is str and key=='texture-'+str(ordinal) and type(name) is str
            and name=='textures/'+str(ordinal).zfill(5)+'.png' and type(length) is int
            and length==frozen_records[ordinal][1] and supplied is record)
        frozen_members.append((key,name,length,record_facts(supplied)))
    cached=dict(mapping(lookup,MAX_TEXTURES))
    require(set(cached)=={row[0] for row in frozen_members})
    require(all(cached[row[0]] is member for row,member in zip(frozen_members,members)))
    for chunk in chunks:
        require(type(chunk) is tuple and len(chunk)==4 and type(chunk[0]) is str and len(chunk[0])==4
            and all(type(value) is int for value in chunk[1:]) and 8<=chunk[1]<chunk[2]<=chunk[3]<=size)
    return (identity,tuple(frozen_members),size,digest,frozen_records,chunks,api)


def _size(stream):
    position=stream.tell();require(type(position) is int and 0<=position<=MAX_FILE,'stream','Invalid stream position')
    stream.seek(0,2);size=stream.tell();stream.seek(position)
    require(type(size) is int and position<=size<=MAX_FILE,'limit','FORM source exceeds1GiB')
    return size


def _identity(stream):
    try:fd=stream.fileno()
    except (AttributeError,OSError,ValueError):return None
    require(type(fd) is int and fd>=0,'stream','Unexpected file descriptor')
    value=os.fstat(fd)
    return value.st_dev,value.st_ino


def _separate(source,output):
    require(output is not source,'stream','Native output must not alias its source')
    left,right=_identity(source),_identity(output)
    require(left is None or right is None or left!=right,'stream','Native output aliases the original file')


def _empty_output(source,output):
    _separate(source,output)
    try:
        require(type(output.tell()) is int and output.tell()==0,'stream','Native output must be empty at position zero')
        require(_size(output)==0 and output.tell()==0,'stream','Native output must be empty at position zero')
    except GameAssetError:
        raise
    except (AttributeError,OSError,TypeError,ValueError) as error:
        raise GameAssetError('stream','Native output must be seekable and writable') from error


def _write(output,raw):
    try:
        before=output.tell()
        require(type(before) is int and before>=0,'stream','Invalid native output position')
        require(output.write(raw)==len(raw),'stream','Short native output write')
        require(output.tell()==before+len(raw),'stream','Native output write changed position unexpectedly')
    except GameAssetError:
        raise
    except (AttributeError,OSError,TypeError,ValueError) as error:
        raise GameAssetError('stream','Native output rejected a binary block') from error


def _closed_output(output,size):
    try:
        require(output.tell()==size and _size(output)==size and output.tell()==size,
            'stream','Native output extent or position differs')
    except GameAssetError:
        raise
    except (AttributeError,OSError,TypeError,ValueError) as error:
        raise GameAssetError('stream','Native output extent is unavailable') from error


class FixedPrefixArchive:
    api_version=1
    codec_id=CODEC_ID
    version='1.0.0'
    can_write=True
    batch_read_api_version=1
    variant=VARIANT
    bytecode=b'\x11'
    declared_version=(2,0,0,0)
    descriptor_size=12

    def __init__(self,check=lambda:None):self.check=check

    def _config(self,config):return configuration(config,self.variant)

    def _facts(self,index):return index_facts(index,self.codec_id)

    def validate_config(self,config):self._config(config)

    def _descriptor(self,raw):
        scaled,mips,image=struct.unpack('<3I',raw)
        require((scaled,mips) in ((0,1),(0,0),(1,0)),'variant','Unsupported literal TXTR descriptor flags')
        return image

    def _scan(self,source,size,*,copy=None,closing=False):
        source.seek(0);require(source.tell()==0,'stream','Source seek was redirected')
        digest=sha256()
        for offset in range(0,size,CHUNK):
            if not closing:self.check()
            count=min(CHUNK,size-offset);require(source.tell()==offset,'stream','Source position changed')
            raw=source.read(count)
            require(type(raw) is bytes and len(raw)==count and source.tell()==offset+count,'stream','Short or redirected native read')
            digest.update(raw)
            if copy is not None:_write(copy,raw)
        require(_size(source)==size,'source_changed','Native source length changed')
        return digest.hexdigest()

    @contextmanager
    def _snapshot(self,source,expected=None):
        size=_size(source);require(size>=16,'archive','Truncated FORM source')
        original_position=source.tell();private=tempfile.TemporaryFile(mode='w+b')
        primary=None;digest=None
        try:
            digest=self._scan(source,size,copy=private)
            require(expected is None or (size,digest)==expected,'source_changed','Native source differs from its original snapshot')
            private.seek(0)
            yield private,size,digest
        except BaseException as error:
            primary=error;raise
        finally:
            failure=None
            try:
                if digest is not None:
                    require(self._scan(source,size,closing=True)==digest,'source_changed','Native source changed during callbacks')
            except BaseException as error:failure=error
            try:source.seek(original_position)
            except BaseException as error:
                if failure is None:failure=error
            private.close()
            if failure is not None:
                if primary is None:raise failure
                primary.add_note('Native source closure also failed: '+type(failure).__name__)

    def _read(self,source,offset,count,size):
        require(type(offset) is int and type(count) is int and 0<=offset<=size-count and 0<count<=MAX_PNG,'archive','Native extent is invalid')
        self.check();source.seek(offset);require(source.tell()==offset,'stream','Private seek was redirected')
        raw=source.read(count);require(type(raw) is bytes and len(raw)==count,'stream','Private native read is truncated')
        return raw

    def _parse(self,source,size,digest):
        root=self._read(source,0,8,size)
        require(root[:4]==b'FORM' and struct.unpack_from('<I',root,4)[0]==size-8,'archive','Expected an exact FORM extent')
        chunks=[];position=8
        while position<size:
            require(len(chunks)<512 and position<=size-8,'limit','FORM chunk table is truncated or exceeds512')
            header=self._read(source,position,8,size);length=struct.unpack_from('<I',header,4)[0];end=position+8+length
            require(end<=size and all(0x21<=value<=0x7e for value in header[:4]),'archive','Invalid FORM chunk extent')
            chunks.append((header[:4].decode('ascii'),position,position+8,end));position=end
        require(position==size and chunks[0][0]=='GEN8','archive','FORM chunks do not cover the original file')
        require(sum(row[0]=='GEN8' for row in chunks)==sum(row[0]=='TXTR' for row in chunks)==1,'archive','Ambiguous GEN8/TXTR chunks')
        gen8=chunks[0];require(gen8[3]-gen8[2]>=60,'archive','GEN8 scalar envelope is truncated')
        require(self._read(source,gen8[2]+1,1,size)==self.bytecode
            and struct.unpack('<4I',self._read(source,gen8[2]+44,16,size))==self.declared_version,
            'variant','Unqualified native bytecode or declared version scalar')
        txtr=next(row for row in chunks if row[0]=='TXTR');body,end=txtr[2:]
        require(end-body>=4,'archive','Truncated TXTR count')
        count=struct.unpack('<I',self._read(source,body,4,size))[0]
        require(2<=count<=MAX_TEXTURES,'limit','TXTR requires2–70 unambiguous internal textures')
        table_end=body+4+4*count;descriptor_end=table_end+self.descriptor_size*count
        require(descriptor_end<=end,'archive','TXTR pointer table exceeds the chunk')
        pointers=struct.unpack('<'+'I'*count,self._read(source,body+4,count*4,size))
        require(pointers==tuple(table_end+i*self.descriptor_size for i in range(count)),'variant','Only contiguous TXTR descriptors are admitted')
        images=[]
        for pointer in pointers:
            image=self._descriptor(self._read(source,pointer,self.descriptor_size,size))
            require(descriptor_end<=image<end and image%128==0,'archive','TXTR image pointer is external, misaligned or out of bounds')
            images.append(image)
        require(images==sorted(set(images)),'archive','TXTR images overlap, alias or are unordered')
        records=[];members=[]
        for ordinal,start in enumerate(images):
            slot_end=images[ordinal+1] if ordinal+1<count else end
            require(57<=slot_end-start<=MAX_PNG,'limit','TXTR image slot exceeds32MiB')
            raw=self._read(source,start,slot_end-start,size)
            width,height,extent,_=png_info(raw,self.check,allow_tail=True)
            record=_Record(start,extent,width,height,slot_end,sha256(memoryview(raw)[:extent]).hexdigest())
            records.append(record);members.append(ArchiveMember('texture-'+str(ordinal),
                'textures/'+str(ordinal).zfill(5)+'.png',extent,state=record))
        return ArchiveIndex(self.codec_id,tuple(members),state=_IndexBound(size,digest,tuple(records),tuple(chunks)))

    def inspect(self,source,config):
        selected=self._config(config)
        with self._snapshot(source) as (private,size,digest):
            result=self._parse(private,size,digest)
            require(self._config(config)==selected,'config','Archive configuration changed')
            return result

    def _close_public(self,index,baseline,config,selected,primary):
        failure=None
        for verify in (lambda:require(self._facts(index)==baseline,'index','Archive snapshot changed'),
                       lambda:require(self._config(config)==selected,'config','Archive configuration changed')):
            try:verify()
            except BaseException as error:
                if failure is None:failure=error
        if failure is not None:
            if primary is None:raise failure
            primary.add_note('Archive public closure also failed: '+type(failure).__name__)

    def read_member(self,source,index,member_key,output,config):
        @contextmanager
        def opened(key):yield output
        return self.read_members(source,index,(member_key,),opened,config)

    def read_members(self,source,index,keys,open_output,config):
        baseline=self._facts(index);selected=self._config(config)
        require(type(keys) is tuple and len(keys)<=MAX_TEXTURES and all(type(key) is str for key in keys)
            and len(set(keys))==len(keys),'contract','Batch keys require a bounded unique tuple')
        facts={row[0]:row for row in baseline[1]};require(set(keys)<=set(facts),'unknown_member','Unknown TXTR texture')
        primary=None
        try:
            with self._snapshot(source,(baseline[2],baseline[3])) as (private,size,digest):
                require(self._facts(self._parse(private,size,digest))==baseline,'source_changed','Native TXTR snapshot differs')
                for key in keys:
                    self.check();record=facts[key][3]
                    raw=self._read(private,record[0],record[1],size)
                    require(sha256(raw).hexdigest()==record[5],'source_changed','Native PNG prefix differs')
                    with open_output(key) as output:
                        _empty_output(source,output)
                        for offset in range(0,len(raw),CHUNK):
                            self.check();_closed_output(output,offset);_write(output,raw[offset:offset+CHUNK])
                        _closed_output(output,len(raw))
        except BaseException as error:primary=error;raise
        finally:self._close_public(index,baseline,config,selected,primary)

    def _target(self,stream,length):
        # Public SDK streams limit each call to8MiB. Use the same64KiB
        # granularity as native sources, preserving exact bounded extents.
        require(type(length) is int and 57<=length<=MAX_PNG,'limit','Replacement PNG exceeds32MiB')
        stream.seek(0);require(stream.tell()==0,'stream','Replacement seek was redirected')
        parts=[]
        for offset in range(0,length,CHUNK):
            self.check();count=min(CHUNK,length-offset)
            require(stream.tell()==offset,'stream','Replacement position changed')
            raw=stream.read(count)
            require(type(raw) is bytes and len(raw)==count and stream.tell()==offset+count,
                'stream','Replacement PNG read was short or redirected')
            parts.append(raw)
        require(_size(stream)==length and stream.read(1)==b'','stream','Replacement PNG extent changed')
        return b''.join(parts)

    def rebuild(self,source,index,replacements,output,config):
        baseline=self._facts(index);selected=self._config(config);_empty_output(source,output)
        targets=dict(mapping(replacements,MAX_TEXTURES));facts={row[0]:row for row in baseline[1]}
        require(set(targets)<=set(facts),'unknown_member','Unknown TXTR replacement')
        primary=None
        try:
            with self._snapshot(source,(baseline[2],baseline[3])) as (private,size,digest):
                require(self._facts(self._parse(private,size,digest))==baseline,'source_changed','Native TXTR snapshot differs')
                total=0
                for key,stream in targets.items():
                    self.check();_separate(source,stream);record=facts[key][3]
                    length=_size(stream);require(length==record[1],'nonrepresentable','Replacement must retain the exact PNG prefix size')
                    total+=length;require(total<=MAX_FILE,'limit','Sequential TXTR targets exceed1GiB')
                    raw=self._target(stream,length)
                    if sha256(raw).hexdigest()==record[5]:continue
                    width,height,extent,new_chunks=png_info(raw,self.check)
                    require((width,height,extent)==(record[2],record[3],record[1]),'nonrepresentable','Replacement PNG changed native geometry or prefix extent')
                    original=self._read(private,record[0],record[1],size)
                    old_chunks=png_info(original,self.check)[3]
                    require(all(kind!=b'snPD' for kind,_,_ in old_chunks),'nonrepresentable',
                        'Source has ambiguous private padding and cannot be edited')
                    require(tuple(original[start:end] for kind,start,end in old_chunks if kind not in (b'IDAT',b'snPD'))
                        ==tuple(raw[start:end] for kind,start,end in new_chunks if kind not in (b'IDAT',b'snPD')),
                        'nonrepresentable','Replacement must preserve original non-image PNG chunks and their order')
                    FixedPrefixPNG(check=self.check).decode(raw,{'variant':IMAGE_VARIANT})
                    private.seek(record[0]);_write(private,raw)
                # A fresh independent parse must retain every native position,
                # member size and FORM chunk. Only per-prefix hashes may differ.
                private.seek(0);changed_digest=self._scan(private,size)
                fresh=self._facts(self._parse(private,size,changed_digest))
                require((fresh[0],fresh[2],fresh[5],fresh[6])==(baseline[0],baseline[2],baseline[5],baseline[6]))
                require(tuple(row[:5] for row in fresh[4])==tuple(row[:5] for row in baseline[4]),'contract','Native texture offsets changed')
                require(self._facts(index)==baseline and self._config(config)==selected,'contract','Archive authority changed before publication')
                _empty_output(source,output)
                private.seek(0)
                for offset in range(0,size,CHUNK):
                    self.check();count=min(CHUNK,size-offset);raw=private.read(count)
                    require(type(raw) is bytes and len(raw)==count,'stream','Private native output read was short')
                    _closed_output(output,offset)
                    _write(output,raw)
                _closed_output(output,size)
        except BaseException as error:primary=error;raise
        finally:self._close_public(index,baseline,config,selected,primary)


class FixedPrefixArchive8(FixedPrefixArchive):
    """Qualified GEN8 1.0.0.505 with contiguous 8-byte TXTR descriptors."""
    codec_id=CODEC_ID8
    variant=VARIANT8
    bytecode=b"\x0f"
    declared_version=(1,0,0,505)
    descriptor_size=8

    def _descriptor(self,raw):
        flags,image=struct.unpack("<2I",raw)
        require(flags==0,"variant","Unsupported TXTR8 descriptor flags")
        return image
