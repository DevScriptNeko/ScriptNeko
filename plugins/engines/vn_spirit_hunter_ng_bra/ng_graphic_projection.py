# SPDX-License-Identifier: GPL-3.0-only
"""Normal SDK projection of proven NG graphic atlas members in PDA2 archives."""
from contextlib import nullcontext
from dataclasses import dataclass
from hashlib import sha256
from struct import Struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .ng_bra_archive import body,index,length,read,rebuild
from .ng_exgr_graphics import HEADER,family,layout


ID='vn_spirit_hunter_ng_bra:graphic-projection'
VARIANT='spirit-hunter-ng-pda2-bc7-graphics-v1'
EXGR=Struct('<4sHH')
YPAC=Struct('<4sIII')
RECORD=Struct('<64sII')


@dataclass(frozen=True)
class Plane:
    key: str
    name: str
    owner: str
    lo: int
    hi: int


def exgr(data,lo,hi,carrier,prefix):
    if lo+EXGR.size>hi:
        raise GameAssetError('bounds','NG graphic EXGr header exceeds its native member')
    magic,n,flags=EXGR.unpack_from(data,lo)
    if magic!=b'EXGr' or flags or not 1<=n<=64:
        raise GameAssetError('variant','Expected the exact NG EXGr member')
    offset=lo+EXGR.size
    result=[]
    for ordinal in range(n):
        if offset+HEADER.size>hi:
            raise GameAssetError('bounds','NG EXGr plane descriptor is truncated')
        header=data[offset:offset+HEADER.size]
        after=offset+HEADER.size+HEADER.unpack(header)[0]
        if after>hi:
            raise GameAssetError('bounds','NG EXGr pixel payload exceeds its native member')
        mode,_,_=family(header)
        if mode=='bc7':
            result.append(Plane(f'{prefix}-{ordinal:03}',f'{prefix}/{ordinal:03}.bc7',carrier,offset,after))
        offset=after
    if offset!=hi:
        raise GameAssetError('bounds','NG EXGr member has unrecognized trailing bytes')
    return result


def ypac(data,header,carrier):
    if len(header)<YPAC.size:
        raise GameAssetError('bounds','NG YPAC graphic directory lacks its header')
    magic,version,amount,row_size=YPAC.unpack_from(header)
    if (magic,version,row_size)!=(b'YPAC',2,RECORD.size) or not 0<amount<=2048 or len(header)!=YPAC.size+amount*row_size:
        raise GameAssetError('variant','Expected the ordinary NG YPAC graphic directory')
    spans=[]
    extent=[]
    for i in range(amount):
        field,size,start=RECORD.unpack_from(header,YPAC.size+i*row_size)
        end=start+size
        if not 0<=start<end<=len(data):
            raise GameAssetError('bounds','NG YPAC member exceeds its data stream')
        extent.append((start,end))
        if field.partition(b'\0')[0].endswith(b'.exg'):
            spans.extend(exgr(data,start,end,carrier,f'{carrier}/ypac-{i:04}'))
    expected=0
    for left,right in sorted(extent):
        if left!=expected:
            raise GameAssetError('bounds','NG YPAC graphic extents overlap or have unknown gaps')
        expected=right
    if expected!=len(data):
        raise GameAssetError('bounds','NG YPAC directory does not account for the complete native file')
    return spans


def project(source):
    raw=index(source)
    named={item.name:item for item in raw.entries}
    all_plans=[]
    for item in raw.entries:
        if item.name.endswith('.exg'):
            data=body(source,item)
            all_plans.extend(exgr(data,0,len(data),item.key,item.key))
        if item.name.endswith('.dat'):
            pointer=named.get(item.name[:-4]+'.hed')
            if pointer is None:
                raise GameAssetError('sources','NG graphics DATA requires its exact HED directory')
            all_plans.extend(ypac(body(source,item),body(source,pointer),item.key))
    result=tuple(all_plans)
    if not result:
        raise GameAssetError('variant','NG graphic BRA has no admitted BC7 planes')
    return ArchiveIndex(ID,tuple(ArchiveMember(plan.key,plan.name,plan.hi-plan.lo) for plan in result),(raw,result))


class NgGraphicsArchive:
    api_version=1
    batch_read_api_version=1
    codec_id=ID
    version='1.0.0'
    can_write=True

    @staticmethod
    def validate_config(config):
        if dict(config)!={'variant':VARIANT}:
            raise GameAssetError('config','Select exact unprotected NG graphical BRA format')

    def inspect(self,source,config):
        self.validate_config(config)
        return project(source)

    def checked(self,source,prior,config):
        self.validate_config(config)
        if type(prior) is not ArchiveIndex or prior.codec_id!=ID:
            raise GameAssetError('snapshot','NG graphics source index type changed')
        raw=index(source)
        if raw!=prior.state[0]:
            raise GameAssetError('snapshot','NG graphics BRA source index changed')
        return raw,{plan.key:plan for plan in prior.state[1]}

    def read_member(self,source,prior,key,output,config):
        self.read_members(source,prior,(key,),lambda _:nullcontext(output),config)

    def read_members(self,source,prior,keys,open_output,config):
        raw,plans=self.checked(source,prior,config)
        if type(keys) is not tuple or len(keys)>len(plans) or len(keys)!=len(set(keys)) or not callable(open_output):
            raise GameAssetError('contract','Expected bounded distinct NG graphic member keys')
        carriers={item.key:item for item in raw.entries}
        current=None
        payload=None
        for key in keys:
            prior.member(key)
            plan=plans[key]
            if current!=plan.owner:
                current=plan.owner
                payload=body(source,carriers[current])
            with open_output(key) as dst:
                if dst is source or length(dst):
                    raise GameAssetError('stream','NG graphic member requires an empty independent output')
                for at in range(plan.lo,plan.hi,65536):
                    data=payload[at:min(at+65536,plan.hi)]
                    if dst.write(data)!=len(data):
                        raise GameAssetError('stream','NG graphic output stopped early')
        self.checked(source,prior,config)

    def rebuild(self,source,prior,replacements,output,config):
        raw,plans=self.checked(source,prior,config)
        carriers={item.key:item for item in raw.entries}
        updated={}
        for key,stream in replacements.items():
            prior.member(key)
            plan=plans[key]
            size=plan.hi-plan.lo
            if stream is source or stream is output or length(stream)!=size:
                raise GameAssetError('stream','NG graphic replacement is not an exact same-size independent plane')
            stream.seek(0)
            new=read(stream,size)
            layout(new)
            owner=plan.owner
            if owner not in updated:
                updated[owner]=bytearray(body(source,carriers[owner]))
            if updated[owner][plan.lo:plan.lo+HEADER.size]!=new[:HEADER.size]:
                raise GameAssetError('metadata','NG graphic edit changed its native crop descriptor')
            updated[owner][plan.lo:plan.hi]=new
        rebuild(source,raw,{key:bytes(data) for key,data in updated.items()},output)
