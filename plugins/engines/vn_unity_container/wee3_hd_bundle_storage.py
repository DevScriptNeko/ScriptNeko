# SPDX-License-Identifier: GPL-3.0-only
"""Exact fixed-span WEE3 UnityFS sidecars, with large nodes private to the reader."""
from collections import Counter
from collections.abc import Mapping
from contextlib import nullcontext
from dataclasses import dataclass
from io import BytesIO

from .archive import _aliases, _size
from .bundle_textures import NodeStream, RangeReader
from .circus_storage import BLOCK, CONFIG as OUTER_CONFIG, CircusBundle, Patch
from .freeze import configuration, mapping
from .snapshot import same
from .wee3_fixed_palette_package import BASE, FixedStreams
from scriptneko.sdk import ArchiveIndex, GameAssetError, NativePackageContext


ID='vn_unity_container:wee3-hd-unityfs-fixed-textures'
VARIANT='wee3-hd-2018-unityfs-fixed-palettes'
CONTEXT=NativePackageContext('und','und')
UNITY='2018.4.0f1'
EXPECTED={
    'assets':(b'CAB-11aae4ba732448b8eafbb8b2a51bc7bf',3898940,1810807996,491,{10:249,12:235,3:4,4:3}),
    'others':(b'CAB-e971604f98dbc3ea51e6280d82685da5',541172,495164224,21,{10:12,12:5,3:1}),
}


def deny(code,message):
    raise GameAssetError(code,message)


class Storage(CircusBundle):
    def __init__(self, carrier, cancellation=None):
        super().__init__(cancellation)
        self.carrier=carrier

    def inspect(self,source,config=OUTER_CONFIG):
        index=self._inspect(source,config,private_node_limit=2*1024**3)
        state=index.state
        player,position=self._string(source,12)
        engine,_=self._string(source,position)
        name,first,second,_,_=EXPECTED[self.carrier]
        witnesses=tuple((n.name,n.offset,n.size,n.flags) for n in state.nodes)
        if (state.format!=6 or state.flags!=0x43 or any(state.metadata[:16]) or state.header_padding or state.data_padding
                or player!=b'5.x.x' or engine!=UNITY.encode('ascii') or state.expanded!=first+second
                or witnesses!=((name,0,first,4),(name+b'.resS',first,second,0))
                or not state.blocks or any(b.flags!=3 or not 0<b.expanded<=BLOCK for b in state.blocks)):
            deny('variant','UnityFS layout differs from the exact WEE3 asset and private resource nodes')
        return index

    @staticmethod
    def rebuilt_nodes(state,total):
        if total!=state.expanded:
            deny('geometry','WEE3 sidecar changes must preserve the virtual stream extent')
        return state.nodes

    def streams(self,source,index):
        reader=RangeReader(source,self,index)
        return {node.name.decode('ascii'):NodeStream(reader,node) for node in index.state.nodes}


@dataclass(frozen=True)
class Snapshot:
    carrier:str
    outer:ArchiveIndex
    inner:ArchiveIndex


class Wee3UnityFS:
    api_version=1
    batch_read_api_version=1
    codec_id=ID
    version='1.0.0'
    can_write=True

    def __init__(self,cancellation=None):
        self.cancellation=cancellation
        self.inner=FixedStreams(cancellation)

    @staticmethod
    def validate_config(config):
        if (not isinstance(config,Mapping) or set(config)!={'variant','carrier'} or config['variant']!=VARIANT
                or type(config['carrier']) is not str or config['carrier'] not in EXPECTED):
            deny('config','Select one exact WEE3 UnityFS image carrier')

    @staticmethod
    def native_settings(cab, sidecar):
        return {'variant':BASE,'unity_version':UNITY,'asset_file':cab,'resource_files':[sidecar],
                'resource_aliases':{f'archive:/{cab}/{sidecar}':sidecar,f'archive:/{sidecar}':sidecar},'text_members':[]}

    def inspect(self,source,config):
        config=configuration(config)
        self.validate_config(config)
        carrier=config['carrier']
        outer=Storage(carrier,self.cancellation)
        layout=outer.inspect(source)
        nodes=outer.streams(source,layout)
        cab,sidecar=nodes
        inner=self.inner.inspect(nodes,self.native_settings(cab,sidecar),context=CONTEXT)
        _,_,_,expected,admitted=EXPECTED[carrier]
        classes=Counter(item.class_id for item in inner.state.asset_index.state.records)
        spans=sorted((m.state.pixel_offset,m.state.pixel_offset+m.state.layout.byte_count) for m in inner.members)
        if (classes!={28:expected,213:expected,142:1}
                or Counter(m.state.layout.native_format for m in inner.members)!=admitted
                or any(m.state.pixel_file!=sidecar or m.state.tail or not m.state.layout.stream_path for m in inner.members)
                or any(a[1]>b[0] for a,b in zip(spans,spans[1:]))):
            deny('variant','WEE3 UnityFS objects, palettes or disjoint pixel extents differ')
        return ArchiveIndex(ID,inner.members,Snapshot(carrier,layout,inner))

    def checked(self,source,index,config):
        fresh=self.inspect(source,config)
        if not same(index,fresh) or any(index._members_by_key.get(m.key) is not m for m in index.members):
            deny('conflict','WEE3 UnityFS projection changed during native access')
        return fresh

    def read_member(self,source,index,key,output,config):
        return self.read_members(source,index,(key,),lambda _:nullcontext(output),config)

    def read_members(self,source,index,keys,open_output,config):
        config=configuration(config)
        fresh=self.checked(source,index,config)
        if type(keys) is not tuple or any(type(key) is not str for key in keys) or len(set(keys))!=len(keys):
            deny('contract','WEE3 bundle read requires unique native texture keys')
        outer=Storage(fresh.state.carrier,self.cancellation)
        streams=outer.streams(source,fresh.state.outer)
        for key in keys:
            with open_output(key) as output:
                if _aliases(source,output):
                    deny('stream','A native read output cannot alias the WEE3 archive')
                self.inner.project(streams,fresh.member(key),output)
        self.checked(source,index,config)

    def rebuild(self,source,index,replacements,output,config):
        config=configuration(config)
        targets=mapping(replacements)
        fresh=self.checked(source,index,config)
        outer=Storage(fresh.state.carrier,self.cancellation)
        inputs=outer.streams(source,fresh.state.outer)
        side=fresh.state.outer.state.nodes[1]
        patches=[]
        for key,stream in targets.items():
            texture=fresh.member(key)
            entry=texture.state
            if (_aliases(stream,source) or _aliases(stream,output) or entry.tail or _size(stream)!=texture.size
                    or outer._read(stream,0,len(entry.prefix))!=entry.prefix):
                deny('geometry','UnityFS texture edits retain the exact fixed-size native envelope')
            start,length=entry.pixel_offset,entry.layout.byte_count
            pixels=b''.join(outer._blocks(stream,len(entry.prefix),length))
            old=b''.join(outer._blocks(inputs[entry.pixel_file],start,length))
            if old==pixels:
                continue
            family=entry.layout.native_format
            if family==10 and any(old[i:i+4]!=pixels[i:i+4] for i in range(0,length,8)):
                deny('palette','BC1 replacement changed the original endpoint pair')
            if family==12 and any(old[i:i+2]!=pixels[i:i+2] or old[i+8:i+12]!=pixels[i+8:i+12]
                                  for i in range(0,length,16)):
                deny('palette','BC3 replacement changed the original color or alpha endpoint pair')
            patches.append(Patch(side.offset+start,side.offset+start+length,BytesIO(pixels),0))
        outer.rebuild_blocks(source,fresh.state.outer.state,tuple(sorted(patches,key=lambda patch:patch.start)),output)
        self.checked(source,index,config)
