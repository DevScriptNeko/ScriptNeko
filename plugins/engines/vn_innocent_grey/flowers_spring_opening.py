# SPDX-License-Identifier: GPL-3.0-only
"""Exact FLOWERS Spring IGA movie member, independent of the generic IGA codec."""
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
import re

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .iga import IgaArchive, MASK, exact, length


ID='vn_innocent_grey:flowers-spring-opening'
FILE='video.iga'
NAME='op.mpg'
MEMBER='opening'
SHA='f36f4a25fce030b2187da04180f8da139defa11e22e912140fe6f979d1e3f4e5'
MOVIE_SHA='39fb69c843819258f8c13f65fe2db12a54fbd7d4ffb005078ddd806414a8c4e6'
SIZE=147234850
EXPECTED_HEADER=bytes.fromhex('494741307631858f02000000020000000d01018c3480090ddfe15ddbe1cf')
CONFIG={'variant':'flowers-spring-en-single-iga-opening-v1'}
START=b'\x00\x00\x01'
VIDEO_CODES=re.compile(rb'\x00\x00\x01[\x00\xb2\xb3\xb5\xb7\xb8]')
EDITABLE=((178,584),(2497,2945))
DISPLAY_EDITABLE=((178,584),(2497,2947))


def require(value, message, code='invalid'):
    if not value:
        raise GameAssetError(code,message)


def parse_program(raw, check):
    """Keep disk packet shape and non-video bytes, extracting only the video ES."""
    require(len(raw)==SIZE-30 and raw[-4:]==START+b'\xb9','Unexpected MPEG program extent')
    keep=sha256()
    video=bytearray()
    counts={0xbb:0,0xbe:0,0xc0:0,0xe0:0}
    kept=0
    for base in range(0,len(raw)-4,2048):
        if not base % (2*1024**2):
            check()
        require(raw[base:base+4]==START+b'\xba' and raw[base+4]>>4==2,'Unexpected MPEG pack header')
        stop=base+2048
        cursor=base+12
        while cursor<stop:
            require(cursor<=stop-6 and raw[cursor:cursor+3]==START,'Invalid MPEG PES header')
            tag=raw[cursor+3]
            require(tag in (0xbb,0xbe,0xc0,0xe0),'Unexpected MPEG PES stream')
            packet=cursor+6
            end=packet+int.from_bytes(raw[cursor+4:packet],'big')
            require(packet<end<=stop,'Unexpected MPEG PES size')
            counts[tag]+=1
            if tag==0xe0:
                payload=packet
                while payload<end and raw[payload]==255:
                    payload+=1
                require(payload<end,'Empty MPEG video packet')
                if raw[payload]&0xc0==0x40:
                    payload+=2
                require(payload<end,'Truncated video packet header')
                mode=raw[payload]>>4
                require(mode in (0,2,3) and (mode or raw[payload]==15),'Invalid MPEG timing header')
                payload+={0:1,2:5,3:10}[mode]
                require(payload<end,'Empty MPEG video payload')
                keep.update(raw[kept:payload])
                # The position/size make this digest sensitive to changed headers
                # or boundaries even if adjacent header content repeats.
                keep.update(payload.to_bytes(4,'big')+end.to_bytes(4,'big'))
                kept=end
                video.extend(raw[payload:end])
            cursor=end
    keep.update(raw[kept:])
    require(counts=={0xbb:1,0xbe:3,0xc0:843,0xe0:71048},'Unexpected MPEG PES counts')
    return video,keep.digest()


def compare_program(stock, proposed, check, editable=EDITABLE):
    base,stock_header=parse_program(stock,check)
    fresh,new_header=parse_program(proposed,check)
    require(stock_header==new_header and len(base)==len(fresh),'Prepared opening changed PES, timing or audio bytes')
    stock_codes=[match.start() for match in VIDEO_CODES.finditer(base)]
    new_codes=[match.start() for match in VIDEO_CODES.finditer(fresh)]
    require(stock_codes==new_codes,'Prepared opening changed native MPEG picture/start-code extents')
    native_view,fresh_view=memoryview(base),memoryview(fresh)
    require(native_view[:stock_codes[0]]==fresh_view[:stock_codes[0]],'Native MPEG leading bytes changed')
    count=0
    changed=0
    for start,end in zip(stock_codes,[*stock_codes[1:],len(base)],strict=True):
        if not count%128:
            check()
        code=base[start+3]
        require(code==fresh[start+3],'Native MPEG picture code changed')
        if code==0:
            picture=any(lo<=count<hi for lo,hi in editable)
            if picture:
                # Compare temporal reference, picture type and VBV delay.
                require(int.from_bytes(base[start+4:start+8],'big')>>3==
                        int.from_bytes(fresh[start+4:start+8],'big')>>3,'MPEG picture reference/type/delay changed')
                changed+=native_view[start:end]!=fresh_view[start:end]
            else:
                require(native_view[start:end]==fresh_view[start:end],'MPEG picture changed outside the qualified intervals')
            count+=1
        else:
            require(native_view[start:end]==fresh_view[start:end],'Native MPEG sequence, group or metadata changed')
    require(count==3197 and changed,'The prepared opening contains no qualified picture changes')


class FlowersSpringOpening:
    api_version=1
    codec_id=ID
    version='1.0.0'
    can_write=True
    config=CONFIG
    editable=EDITABLE

    def __init__(self,cancellation=None):
        self.cancellation=cancellation

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @classmethod
    def validate_config(cls,config):
        require(isinstance(config,Mapping) and dict(config)==cls.config,'Select the exact FLOWERS Spring movie source','config')

    def inspect(self,source,config):
        self.validate_config(config)
        require(length(source)==SIZE,'The scoped IGA has a different native extent','variant')
        source.seek(0)
        prefix=exact(source,30)
        require(prefix==EXPECTED_HEADER,'The scoped IGA header did not match the stock movie entry','variant')
        return ArchiveIndex(self.codec_id,(ArchiveMember(MEMBER,NAME,SIZE-30),),prefix)

    def read_member(self,source,archive,key,output,config):
        fresh=self.inspect(source,config)
        require(fresh==archive and archive.state==fresh.state,'Native IGA snapshot changed','snapshot')
        IgaArchive(self.cancellation).transfer(source,30,fresh.member(key).size,output,MASK)

    def rebuild(self,source,index,replacements,output,config):
        fresh=self.inspect(source,config)
        require(fresh==index and fresh.state==index.state,'Native IGA snapshot changed','snapshot')
        require(not replacements,'Use the validated prepared opening path for edits','conflict')
        require(source is not output and length(output)==0,'Expected an independent blank output','stream')
        IgaArchive(self.cancellation).transfer(source,0,SIZE,output)

    def verify_prepared(self,original,prepared,stock_mpeg,edited_mpeg,check):
        prior=self.inspect(original,self.config)
        candidate=self.inspect(prepared,self.config)
        require(prior.state==candidate.state,'The prepared IGA directory changed')
        reader=IgaArchive(self.cancellation)
        for native,temporary in ((original,stock_mpeg),(prepared,edited_mpeg)):
            check()
            with temporary.open('xb') as target:
                reader.transfer(native,30,SIZE-30,target,MASK)
        old=stock_mpeg.read_bytes()
        require(sha256(old).hexdigest()==MOVIE_SHA,'Stock MPEG does not match the qualified source','source_changed')
        compare_program(old,edited_mpeg.read_bytes(),check,self.editable)


class FlowersSpringOpeningV2(FlowersSpringOpening):
    codec_id='vn_innocent_grey:flowers-spring-opening-v2'
    config={'variant':'flowers-spring-en-four-iga-opening-intervals-v2'}
    editable=((178, 584), (2108, 2180), (2497, 2945), (2945, 2963))


class FlowersSpringOpeningV3(FlowersSpringOpening):
    codec_id='vn_innocent_grey:flowers-spring-opening-v3'
    config={"variant": 'flowers-spring-en-five-iga-opening-intervals-v3'}
    editable=((178, 584), (2108, 2180), (2497, 2945), (2945, 2963), (2963, 3089))


class FlowersSpringOpeningV4(FlowersSpringOpening):
    codec_id = 'vn_innocent_grey:flowers-spring-opening-v4'
    config = {"variant": 'flowers-spring-en-twelve-iga-opening-intervals-v4'}
    editable = ((178, 584), (860, 1256), (1577, 1588), (1611, 2002), (2002, 2268), (2268, 2280), (2280, 2397), (2397, 2448), (2470, 2497), (2497, 2945), (2945, 2963), (2963, 3089))
