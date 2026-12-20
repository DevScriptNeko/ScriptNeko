# SPDX-License-Identifier: GPL-3.0-only
"""Fixed native baseline and prepared WebM admission for two BUSTAFELLOWS carriers."""
from dataclasses import dataclass
from hashlib import sha256

from scriptneko.sdk import ArchiveIndex, GameAssetError
from .bundle_textures import RangeReader
from .bustafellows_movie_baseline import CHUNK, region_digest, require
from .circus_storage import BLOCK, CONFIG, CircusBundle
from .wee3_hd_movie_baseline import webm


@dataclass(frozen=True)
class Contract:
    codec_id: str
    variant: str
    cab_name: bytes
    cab_bytes: int
    resource_bytes: int
    stock_bytes: int
    stock_sha256: str
    block_count: int
    anchors: tuple


class Carrier(CircusBundle):
    def checked(self, stream, contract):
        index=self._inspect(stream,CONFIG,private_node_limit=2*1024**3)
        state=index.state
        require(state.format==6 and state.flags==0x43 and not any(state.metadata[:16])
                and not state.header_padding and not state.data_padding,'BUSTAFELLOWS UnityFS media header changed')
        require(tuple((part.name,part.offset,part.size,part.flags) for part in state.nodes)==
                ((contract.cab_name,0,contract.cab_bytes,4),
                 (contract.cab_name+b'.resource',contract.cab_bytes,contract.resource_bytes,0)),
                'BUSTAFELLOWS native media nodes or extents changed')
        require(len(state.blocks)==contract.block_count and all(0<block.expanded<=BLOCK and block.flags in (0,3)
                for block in state.blocks),'BUSTAFELLOWS media storage layout changed')
        return index


def compare(codec, original, edited, before, after, contract, checkpoint):
    copied=[]
    for stock,prepared in zip(before.blocks,after.blocks,strict=True):
        checkpoint()
        require((stock.virtual,stock.expanded)==(prepared.virtual,prepared.expanded),'Native UnityFS virtual block range changed')
        old=codec._read(original,stock.physical,stock.stored)
        new=codec._read(edited,prepared.physical,prepared.stored)
        if (old,stock.flags)==(new,prepared.flags):
            if copied:
                source_at,target_at,length=copied[-1]
                if (source_at+length,target_at+length)==(stock.physical,prepared.physical):
                    copied[-1]=(source_at,target_at,length+stock.stored)
                    continue
            copied.append((stock.physical,prepared.physical,stock.stored))
            continue
        start,stop=stock.virtual,stock.virtual+stock.expanded
        overlaps=[(max(contract.cab_bytes+offset-start,0),min(contract.cab_bytes+offset+size-start,stock.expanded))
                  for _,offset,size in contract.anchors if contract.cab_bytes+offset<stop and start<contract.cab_bytes+offset+size]
        require(overlaps,'A replacement changed outside qualified media extents')
        if overlaps==[(0,stock.expanded)]:
            continue
        old=codec._decode(old,stock.expanded,stock.flags,BLOCK)
        new=codec._decode(new,prepared.expanded,prepared.flags,BLOCK)
        end=0
        for lo,hi in overlaps:
            require(old[end:lo]==new[end:lo],'A replacement changed another native asset')
            end=hi
        require(old[end:]==new[end:],'A replacement changed another native asset')
    return tuple(copied)


class NativeBaseline:
    api_version=1
    version='1.0.0'
    can_write=True

    def __init__(self,cancellation=None):
        self.cancellation=cancellation

    def validate_config(self,config):
        if dict(config)!={'variant':self.contract.variant}:
            raise GameAssetError('config','Select the exact registered BUSTAFELLOWS media carrier')

    def inspect(self,source,config):
        self.validate_config(config)
        item=Carrier(self.cancellation).checked(source,self.contract)
        if item.state.size!=self.contract.stock_bytes:
            raise GameAssetError('source_fingerprint','Expected exact stock BUSTAFELLOWS media bytes')
        return ArchiveIndex(self.codec_id,())

    def read_member(self,source,index,member_key,output,config):
        raise GameAssetError('unknown_member','The pinned native carrier exposes no independent editable member')

    def rebuild(self,source,index,replacements,output,config):
        if source is output or index!=self.inspect(source,config) or replacements:
            raise GameAssetError('contract','The pinned media carrier supports SDK exact copying')
        source.seek(0)
        checksum=sha256()
        remaining=self.contract.stock_bytes
        while remaining:
            if self.cancellation is not None:
                self.cancellation.check()
            part=source.read(min(1024**2,remaining))
            require(0<len(part)<=remaining and output.write(part)==len(part),'The pinned media carrier could not be copied')
            checksum.update(part)
            remaining-=len(part)
        require(not source.read(1) and checksum.hexdigest()==self.contract.stock_sha256,'Stock BUSTAFELLOWS media changed')

    def verify_prepared_bundle(self,original,edited,checkpoint,*,include_copy_ranges=False):
        spec=self.contract
        codec=Carrier(self.cancellation)
        stock,supplied=codec.checked(original,spec),codec.checked(edited,spec)
        head,current=stock.state,supplied.state
        require(head.prefix[:head.size_field]==current.prefix[:current.size_field],'A replacement changed the Unity header')
        ranges=compare(codec,original,edited,head,current,spec,checkpoint)
        old,new=RangeReader(original,codec,stock),RangeReader(edited,codec,supplied)
        require(old.read(0,spec.cab_bytes)==new.read(0,spec.cab_bytes),'A replacement changed native VideoClip descriptors')
        edited_names=[]
        for name,offset,size in spec.anchors:
            start=spec.cab_bytes+offset
            if region_digest(old,start,size,checkpoint)==region_digest(new,start,size,checkpoint):
                continue

            def read(at,length):
                require(0<=at<=at+length<=size and length<=CHUNK,'A WebM element escaped its registered extent')
                return new.read(start+at,length)

            webm(read,size)
            edited_names.append(name)
        require(edited_names,'No qualified BUSTAFELLOWS movie changes')
        return (tuple(edited_names),ranges) if include_copy_ranges else tuple(edited_names)


class ExpandedMovie(NativeBaseline):
    codec_id='vn_unity_container:bustafellows-movie-29'
    contract=Contract(codec_id,'bustafellows-steam-movie-carrier-v2',b'CAB-bce0a639cb2bd429155a356006be46ff',
                      17065,1087460314,1078766049,
                      'd613695f83fa71b64468af9460cc7db67ab7e49439dc12e234db933df5eacf82',8297,(
        ('mv_09', 0, 11613300),
        ('mv_32', 11613300, 125931882),
        ('mv_15', 137545182, 11675337),
        ('mv_13', 149220519, 10162026),
        ('mv_05', 159382545, 6633979),
        ('mv_26', 166016524, 56584909),
        ('mv_12', 222601433, 10056799),
        ('mv_04', 232658232, 8303566),
        ('mv_28', 240961798, 96173260),
        ('mv_02', 337135058, 21819743),
        ('mv_19', 358954801, 665771),
        ('mv_20', 362020494, 760037),
        ('mv_16', 362780531, 11265784),
        ('mv_31', 374046315, 109887476),
        ('mv_29', 483933791, 84527586),
        ('mv_17', 568461377, 10332835),
        ('mv_21', 584732183, 47061679),
        ('mv_27', 631793862, 87658275),
        ('mv_30', 719452137, 78576770),
        ('mv_23', 798028907, 47108892),
        ('mv_18', 845137799, 10307790),
        ('mv_06', 855445589, 10322372),
        ('mv_24', 876616329, 45921521),
        ('mv_14', 922537850, 9639771),
        ('mv_03', 932177621, 7871282),
        ('mv_01', 940048903, 23086849),
        ('mv_22', 969435301, 46615432),
        ('mv_25', 1016050733, 46271281),
        ('mv_11', 1062322014, 25138300),
    ))



class BackgroundMovie(NativeBaseline):
    codec_id='vn_unity_container:bustafellows-bgmov'
    contract=Contract(codec_id,'bustafellows-steam-bgmov-carrier-v1',b'CAB-65e03dc1007a921b6d4070b1c0ec8c2a',
                      10941,98219283,98191546,
                      '14f5614b48e0bb891bd9e979abf25f7ed5ef75e4764c971db792901eb460fe4c',750,(
        ('bg_05A', 14507803, 9405265),
        ('bg_02B', 23913068, 7016384),
        ('bg_02C', 55112910, 5744171),
        ('bg_02A', 79847898, 6602907),
    ))
