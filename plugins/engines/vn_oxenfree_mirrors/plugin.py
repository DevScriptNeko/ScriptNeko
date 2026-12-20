# SPDX-License-Identifier: GPL-3.0-only
"""Prepared unsigned BC6H DDS for verified pairs of stock Unity scene and loose cubemaps."""
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
from struct import pack,unpack_from
from scriptneko.sdk import ArchiveIndex,ArchiveMember,Cancellation,GameAssetError,NativePackageContext
from .archive import _aliases,_size,_write
from .oxenfree_scene_storage import OxenfreeSceneBundle
from .serialized import SerializedArchiveCodec,VARIANT
from .pins import GROUPS

COUNT=131232
HEADER=b'DDS '+pack('<36I',124,0xA1007,128,128,16384,0,8,*([0]*11),32,4,int.from_bytes(b'DX10','little'),0,0,0,0,0,
                    0x401008,0xFE00,0,0,0,95,3,4,1,0)
CONFIG={'variant':VARIANT,'unity_version':'6000.0.59f2'}
KEY='synchronized-cube'

def need(ok,message,code='variant'):
    if not ok:
        raise GameAssetError(code,message)

def digest(raw):
    return sha256(raw).hexdigest()

def validate_dds(raw):
    need(type(raw) is bytes and len(raw)==len(HEADER)+COUNT and raw.startswith(HEADER),
         'Supply one canonical 128 × 128 BC6H UF16 DX10 DDS cubemap with six faces and eight mip levels')
    pixels=raw[len(HEADER):]
    need(not any((x&31) in (19,23,27,31) for x in pixels[::16]),'DDS contains a reserved BC6H mode')
    return pixels

class PairedCube:
    api_version,version,codec_id,can_write=2,'1.0.0','vn_oxenfree_mirrors:paired-cube',True

    def __init__(self,cancellation=None):
        self.cancel=cancellation or Cancellation()

    @staticmethod
    def validate_config(config):
        need(isinstance(config,Mapping) and set(config)=={'scene'} and type(config['scene']) is str and config['scene'] in GROUPS,
             'Select a supported Windows reflection scene','config')

    def validate_context(self,config,*,context):
        self.validate_config(config)
        need(type(context) is NativePackageContext and context.source_locale=='en','Use the English Windows capture profile','context')

    def _read(self,stream,size):
        need(_size(stream)==size,'Unexpected native input size','source_changed')
        saved=stream.tell()
        output=BytesIO()
        try:
            stream.seek(0)
            while output.tell()<size:
                self.cancel.check()
                block=stream.read(min(65536,size-output.tell()))
                need(block and len(block)<=size-output.tell(),'Truncated native source')
                output.write(block)
            return output.getvalue()
        finally:
            stream.seek(saved)

    def stock(self,sources,config,context):
        self.validate_context(config,context=context)
        group=GROUPS[config['scene']]
        need(set(sources)==set(group['files']),'This scene requires its three original files','sources')
        data={}
        for path,entry in group['files'].items():
            data[path]=self._read(sources[path],entry['size'])
            need(digest(data[path])==entry['sha256'],'The selected file differs from the verified original','source_changed')
        scene,loose,side=group['files']
        at=group['stock_offset']
        pixels=data[side][at:at+COUNT]
        need(len(pixels)==COUNT and digest(pixels)==group['stock_body_sha256'],'Wrong stock reflection data')
        return group,data,pixels

    def _index(self,config):
        return ArchiveIndex(self.codec_id,(ArchiveMember(KEY,config['scene']+'.dds',COUNT+len(HEADER)),),config['scene'])

    def inspect(self,sources,config,*,context):
        self.stock(sources,config,context)
        return self._index(config)

    def export_dds(self,sources,config,*,context):
        return HEADER+self.stock(sources,config,context)[2]

    def read_member(self,sources,index,key,output,config,*,context):
        data=self.export_dds(sources,config,context=context)
        need(index==self._index(config) and key==KEY,'Unknown reflection snapshot','snapshot')
        need(not any(_aliases(s,output) for s in sources.values()) and not _size(output) and output.tell()==0,'Select an independent output','stream')
        _write(output,data)

    def _loose(self,body,side,group,target):
        codec=SerializedArchiveCodec(self.cancel)
        directory=codec.inspect(BytesIO(body),CONFIG)
        found=[m for m in directory.members if m.state.class_id==89 and m.state.path_id==group['path_id']]
        need(len(found)==1,'Expected one captured loose reflection')
        item=found[0]
        offset=directory.state.data_offset+item.state.relative_offset
        old=body[offset:offset+item.size]
        need(digest(old)==group['object_sha256'] and old[116:128]==pack('<QI',group['stock_offset'],COUNT),
             'Wrong loose reflection reference')
        position=(len(side)+15)&~15
        result=body[:offset+116]+pack('<Q',position)+body[offset+124:]
        fresh=codec.inspect(BytesIO(result),CONFIG)
        need(directory.members==fresh.members,'Serialized directory changed','readback')
        return result,side+bytes(position-len(side))+target

    def _scene(self,source,group,stock,target):
        codec=OxenfreeSceneBundle(self.cancel)
        reader=BytesIO(source)
        outer=codec.inspect(reader)
        nodes=[n for n in outer.state.nodes if n.name==group['node'].encode() and n.flags==4]
        need(len(nodes)==1,'Wrong scene asset node')
        node=nodes[0]
        output=BytesIO()
        with codec.expanded(reader,outer) as expanded:
            expanded.seek(node.offset)
            raw=expanded.read(node.size)
            directory=SerializedArchiveCodec(self.cancel).inspect(BytesIO(raw),CONFIG)
            found=[m for m in directory.members if m.state.class_id==89]
            need(len(found)==1 and found[0].state.path_id==group['inline_id'],'Unexpected inline reflection')
            item=found[0]
            start=directory.state.data_offset+item.state.relative_offset
            need(item.size==131440 and unpack_from('<I',raw,start+112)==(COUNT,) and raw[start+116:start+116+COUNT]==stock,
                 'The original sidecar and scene disagree','conflict')
            del raw
            expanded.seek(node.offset+start+116)
            need(expanded.write(target)==COUNT,'Short reflection write','stream')
            codec.write_scene(reader,outer,expanded,output)
        return output.getvalue()

    def merge_dds(self,sources,outputs,uploads,config,*,context,enabled=False,reserved=()):
        """Select one or both matching owner names. Other writers must reserve their complete paths."""
        self.validate_context(config,context=context)
        scene,loose,side=GROUPS[config['scene']]['files']
        need(enabled is True and isinstance(uploads,Mapping) and set(uploads)<={scene,loose},
             'Opt into one matched scene and loose reflection pair','conflict')
        need(isinstance(reserved,(list,tuple,set,frozenset)) and all(type(p) is str for p in reserved),
             'Expected reserved source paths','conflict')
        busy={p.replace('\\','/').casefold() for p in reserved}
        need(not busy.intersection(p.casefold() for p in (scene,loose,side)),'Reflection source already in use','conflict')
        targets={validate_dds(value) for value in uploads.values()}
        need(len(targets)<=1,'The loose and bundled reflection changes disagree','conflict')
        need(set(outputs)==set(sources),'Provide three independent outputs','stream')
        handles=list(sources.values())
        for out in outputs.values():
            need(not _size(out) and out.tell()==0 and not any(_aliases(x,out) for x in handles),'Use independent empty output files','stream')
            handles.append(out)
        group,raw,stock=self.stock(sources,config,context)
        target=next(iter(targets),stock)
        if target!=stock:
            raw[loose],raw[side]=self._loose(raw[loose],raw[side],group,target)
            raw[scene]=self._scene(raw[scene],group,stock,target)
        for key,body in raw.items():
            for at in range(0,len(body),65536):
                self.cancel.check()
                _write(outputs[key],body[at:at+65536])

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        self.validate_context(config,context=context)
        need(index==self._index(config) and isinstance(replacements,Mapping) and set(replacements)<={KEY},
             'Use the captured synchronized DDS only','snapshot')
        uploads={}
        if KEY in replacements:
            incoming=replacements[KEY]
            need(not any(_aliases(incoming,s) for s in (*sources.values(),*outputs.values())),'DDS must be independent','stream')
            uploads[next(iter(GROUPS[config['scene']]['files']))]=self._read(incoming,len(HEADER)+COUNT)
        self.merge_dds(sources,outputs,uploads,config,context=context,enabled=True)

def setup(context):
    host=context.host
    cancel=Cancellation(lambda:host.invocation.cancellation.requested) if host is not None else None
    context.register_package_codec(PairedCube(cancel))

