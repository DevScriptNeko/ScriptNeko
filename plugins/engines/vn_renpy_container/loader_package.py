# SPDX-License-Identifier: GPL-3.0-only
"""An RPA and exact vendor loader dependencies form one inseparable input."""
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from scriptneko.sdk import ArchiveIndex, Cancellation, GameAssetError, NativeFile, NativePackageContext, native_context_to_dict
from .archive import RPA3Python2ArchiveCodec, length, aliases
from .jpeg_png import LEGACY_VARIANT, VARIANT

CID='vn_renpy_container:rpa3-qualified-image-loader'
RPA_CONFIG={'variant':'rpa-3.0-python2-single-segment-v1'}
LOADERS=MappingProxyType({
    'lib/windows-i686/SDL2_image.dll':'4e955fd27361d3f8a8b8ecdbf5bed7158967aa22ebfeb2e58449696f25fb2217',
    'lib/windows-i686/Lib/pygame_sdl2/image.pyd':'d664fb9aa7440a34d7155d96eb76a757feb7a09981470733544c87d931d75d58',
    'lib/windows-i686/Lib/pygame_sdl2/version.pyo':'e065ec47b4212d4edbd1344eebc99dd58bca63513a0f31485b28678e7fac1a02',
    'renpy/display/pgrender.py':'d3b40fa23b17661e85d25ad7c9af421f38c8d7c042f256f09266616994cf2382',
})

LEGACY_LOADERS=MappingProxyType({
    'lib/windows-i686/SDL2_image.dll':'4e955fd27361d3f8a8b8ecdbf5bed7158967aa22ebfeb2e58449696f25fb2217',
    'lib/windows-i686/Lib/pygame_sdl2/image.pyd':'4a1ee36864ffdba5b3806b11c9061dc3716afbb324147129a612c188135ac25f',
    'lib/windows-i686/Lib/pygame_sdl2/version.pyo':'1b7ddb987738bf8596f420c2a7d110b58e4f3f0c7b1860bf9745b82849e9e4c6',
    'renpy/display/pgrender.py':'472e2fd7b749fe2a453920a3c2ef0765fe6296384b6eafaadf8e2c2b94cf3345',
    'lib/windows-i686/SDL2.dll':'eca3fcc5df102240c26af6f7232e5de57304ac85310b6bd82b3cb948127b22ea',
    'lib/windows-i686/libjpeg-62.dll':'6b38cf0deaab5e82acc1142760705e2434dfcc7f40679c5fb45c632a0685f2db',
    'lib/windows-i686/libpng-3.dll':'a14ecd1154d81b2d873b2c6996366ee923a93d29e18257f7614abc97f55c3e47',
    'lib/windows-i686/zlib1.dll':'3340bb3f9279b415437e44272e79fd75f703cf59826e90bc42cde399ee847a1b',
    'lib/windows-i686/Microsoft.VC90.CRT.manifest':'ff718390133b400ee679177b2902bbb918db148bbb4ababa03d0a1df325b3303',
    'lib/windows-i686/libgcc_s_sjlj-1.dll':'1e74b5a112e7c2c96bb2540f209ea71f5b02826019c92590e9b566989aeb910e',
    'lib/windows-i686/msvcr90.dll':'ed0170d3de86da33e02bfa1605eec8ff6010583481b1c530843867c1939d2185',
    'lib/windows-i686/python27.dll':'4bf70e90594a6d3fbc042747bb314f541e84c0d5f7ec1cf82beac0afd94b5348',
    'lib/windows-i686/libwinpthread-1.dll':'d83b27ed65100b50ab981715b2a6ee58be9fd818d9819387e7e5dbffe75e82f2',
})


SEKIMEIYA_VARIANT='steam-1432500-renpy-744-x64-lossless-jpeg-v1'
SEKIMEIYA_LOADERS=MappingProxyType({'lib/windows-x86_64/librenpython.dll': '5460aa3e3e298ea9f7f47f3545c0faedb74d6463df36286426e4c1f7122997ff',
 'lib/windows-x86_64/libpython2.7.dll': '069f6cf64e8651db47d4a75953e2d7e49a59559ba207d1597fe591255baf1dc8',
 'renpy/display/pgrender.pyo': 'cae8fc8c4a065fe9f093204bce9fa10b8a664d1edef95ba0c4d21f3e6dd5a7cd',
 'renpy/display/im.pyo': '84f6e2029ac80241b39097ae4e3d680f0237da8a139a7639ecc6d8e6c32703b6',
 'renpy/loader.pyo': '932b3f00dddecf63a32ece3d1a0158524e3f914cdff7f89ced93e37b7143d03e',
 'renpy/vc_version.pyo': '2ad3112e9bea0c4c83c9e0b0abcb2c471bfde358f50e3155300da54f35ba46fb'})


def loader_pins(variant):
    if variant==SEKIMEIYA_VARIANT:
        return SEKIMEIYA_LOADERS
    return LEGACY_LOADERS if variant==LEGACY_VARIANT else LOADERS


def fail(message,code='contract'):raise GameAssetError(code,message)


def capture(value,maximum):
    if not isinstance(value,Mapping) or not 0<=len(value)<=maximum:fail('Expected a bounded native mapping')
    declared=len(value);result={};budget=0
    for ordinal,pair in enumerate(value.items()):
        if ordinal>=maximum or type(pair) not in (tuple,list) or len(pair)!=2:fail('Native mapping changed during capture')
        key,item=pair
        if type(key) is not str or not 1<=len(key)<=1024 or key in result:fail('Native mapping requires unique bounded text keys')
        budget+=len(key)
        if budget>2*1024**2:fail('Native mapping key budget exceeded','limit')
        result[key]=item
    if len(result)!=declared or len(value)!=declared:fail('Native mapping changed during capture')
    return result


def configuration(value):
    config=capture(value,2)
    if set(config)!={'variant','archive_file'} or type(config['variant']) is not str or config['variant'] not in (VARIANT,LEGACY_VARIANT,SEKIMEIYA_VARIANT):
        fail('Select the exact qualified image-loader package','config')
    name=config['archive_file'];NativeFile(name)
    if not name.endswith('.rpa') or (config['variant']==SEKIMEIYA_VARIANT and name!='game/images.rpa'):
        fail('Qualified package requires its exact RPA path','config')
    return name,config['variant']


@dataclass(frozen=True,slots=True)
class Snapshot:
    archive_name:str
    loader_variant:str
    native:ArchiveIndex


class QualifiedImageLoaderPackage:
    api_version=2
    codec_id=CID
    version='1.0.0'
    can_write=True
    batch_read_api_version=1

    def __init__(self,cancellation=None):
        self.cancellation=cancellation if cancellation is not None else Cancellation()
        self.native=RPA3Python2ArchiveCodec(self.cancellation)

    @staticmethod
    def validate_config(config):configuration(config)

    def validate_context(self,config,*,context):
        configuration(config)
        if type(context) is not NativePackageContext:fail('Explicit native context required','context')
        native_context_to_dict(context)

    def inputs(self,sources,config,context):
        self.validate_context(config,context=context);name,variant=configuration(config)
        loaders=loader_pins(variant)
        streams=capture(sources,1+len(loaders))
        if set(streams)!={name,*loaders}:fail('Provide the RPA and all required loader files','sources')
        values=list(streams.values())
        if any(aliases(a,b) for i,a in enumerate(values) for b in values[i+1:]):fail('Package input streams must be distinct','stream')
        self.verify_loaders(streams,variant)
        return streams,name,variant

    def verify_loaders(self,streams,variant):
        for name,expected in loader_pins(variant).items():
            self.cancellation.check();stream=streams[name];size=length(stream)
            limit=20 if variant==SEKIMEIYA_VARIANT else (4 if variant==LEGACY_VARIANT else 2)
            if not 0<size<=limit*1024**2:fail('Image loader exceeds its qualified size bound','limit')
            actual=self.native.copy(stream,0,size)
            if actual.hex()!=expected:fail('Image loader does not match the qualified vendor build','source_fingerprint')

    def checked(self,index,name,variant):
        if (type(index) is not ArchiveIndex or type(index.codec_id) is not str or index.codec_id!=CID
                or type(index.api_version) is not int or index.api_version!=1 or type(index.state) is not Snapshot
                or type(index.state.archive_name) is not str or index.state.archive_name!=name
                or type(index.state.loader_variant) is not str or index.state.loader_variant!=variant
                or type(index.state.native) is not ArchiveIndex or index.members is not index.state.native.members
                or type(index._members_by_key) is not MappingProxyType
                or len(index._members_by_key)!=len(index.members)):
            fail('Qualified loader package snapshot changed','index')
        if any(index._members_by_key.get(m.key) is not m for m in index.members):fail('Package member lookup changed','index')
        return index.state.native

    def inspect(self,sources,config,*,context):
        streams,name,variant=self.inputs(sources,config,context)
        native=self.native.inspect(streams[name],RPA_CONFIG)
        result=ArchiveIndex(CID,native.members,Snapshot(name,variant,native))
        self.verify_loaders(streams,variant)
        return result

    def read_member(self,sources,index,member_key,output,config,*,context):
        streams,name,variant=self.inputs(sources,config,context);native=self.checked(index,name,variant);seal=index.state
        if any(aliases(output,s) for s in streams.values()):fail('Member output must be separate from all inputs','stream')
        self.native.read_member(streams[name],native,member_key,output,RPA_CONFIG)
        self.verify_loaders(streams,variant);self.checked(index,name,variant)
        if index.state is not seal:fail('Package snapshot changed during output','index')

    def read_members(self,sources,index,member_keys,open_output,config,*,context):
        from contextlib import contextmanager
        streams,name,variant=self.inputs(sources,config,context);native=self.checked(index,name,variant);seal=index.state
        if not callable(open_output):fail('Batch output factory must be callable')
        @contextmanager
        def guarded(key):
            with open_output(key) as output:
                if any(aliases(output,s) for s in streams.values()):fail('Member output must be separate from all inputs','stream')
                yield output
        self.native.read_members(streams[name],native,member_keys,guarded,RPA_CONFIG)
        self.verify_loaders(streams,variant);self.checked(index,name,variant)
        if index.state is not seal:fail('Package snapshot changed during output','index')

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        streams,name,variant=self.inputs(sources,config,context);native=self.checked(index,name,variant);seal=index.state
        outputs=capture(outputs,len(streams));changes=capture(replacements,100000)
        if set(outputs)!=set(streams):fail('Rebuild requires the exact native outputs','sources')
        inputs=[*streams.values(),*changes.values()];values=list(outputs.values())
        if (any(aliases(out,source) for out in values for source in inputs)
                or any(aliases(a,b) for i,a in enumerate(values) for b in values[i+1:])):
            fail('Native output streams must be separate from every input and replacement','stream')
        for output in values:
            if length(output)!=0 or output.tell()!=0:fail('Native outputs must be empty at position zero','stream')
        self.native.rebuild(streams[name],native,changes,outputs[name],RPA_CONFIG)
        self.verify_loaders(streams,variant);self.checked(index,name,variant)
        for loader,expected in loader_pins(variant).items():
            size=length(streams[loader]);copied=self.native.copy(streams[loader],0,size,outputs[loader])
            if copied.hex()!=expected:fail('Loader changed while being copied','source_fingerprint')
        self.verify_loaders(streams,variant);self.checked(index,name,variant)
        if index.state is not seal:fail('Package snapshot changed during rebuild','index')
