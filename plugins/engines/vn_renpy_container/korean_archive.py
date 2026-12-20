# SPDX-License-Identifier: GPL-3.0-only
"""Exact Analogue Korean RPA with original RPT and local actor witnesses."""
from collections import defaultdict
from collections.abc import Mapping
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError

from .archive import PY2_VARIANT, RPA3Python2ArchiveCodec, aliases, fail, length
from .analogue_message_pages import AnalogueMessagePages
from .compiled import ADDED_LEGACY_VARIANT, CompiledRpycLiterals
from .korean_rpt import AnalogueKoreanExtendedRpt, EXTRA_CONFIG as EXTRA_FORMAT, AnalogueKoreanRpt, CONFIG as RPT_FORMAT, ENVELOPE, U32, read_pairs, MAX_NATIVE

ID="vn_renpy_container:analogue-korean-rpa"
CONFIG={"variant":"analogue-korean-rpa-context-v1"}
NATIVE={"variant":PY2_VARIANT}
RPT="korean.rpt"
MESSAGE={"variant":"analogue-translation-ko-v1"}
SOURCES={
    "script.rpyc":"fe1f3ebf0649e812b7b9e5ae03baca043fdd3d1401a7b65ed4ab94f144ede1a3",
    "act2-mute.rpyc":"ebb1f3d6cc36660a505d4cc7235e39110512aae368af527762cb9b197f47e4ac",
    "act2-hyunae.rpyc":"ba335d410b3c7e63ffdc22c411d2aabf12162d788bb93c48a9cfe276b28fc739",
    "act3-mute.rpyc":"83e82290348033f1ca80e0a2b62f674039892650b9965df693edd9143093fabd",
    "act1.rpyc":"c40b189db6e2f74589b0c8f3fddacb174dd5439ae025eda40f606134dfcb95bb",
    "act3-hyunae.rpyc":"33d775bad45358886d52a75f943dc2fd5dd933512b4f72d36f2c2e2b252aac84",
}
MAX_FORMAT_BYTES=2*1024**2


def verify_edit(codec,before,requested,config):
    try:
        old=codec.parse(before,config)
        new=codec.parse(requested,config)
        changes={a.key:b.source for a,b in zip(old.units,new.units,strict=True) if a.source!=b.source}
        if codec.render(old,changes,config)!=requested:
            fail("variant","Analogue replacement changed original structural or actor data")
    except (FormatError,ValueError) as error:
        fail("variant","Cannot verify Korean Analogue replacement against original data")


class AnalogueKoreanArchive:
    api_version=1
    batch_read_api_version=1
    codec_id=ID
    version="1.0.0"
    can_write=True
    selector=CONFIG
    rpt_codec=AnalogueKoreanRpt
    rpt_format=RPT_FORMAT

    def __init__(self,cancellation=None):
        self.native=RPA3Python2ArchiveCodec(cancellation)
        self.compiled=CompiledRpycLiterals(cancellation)
        self.cached=None

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!=self.selector:
            fail("config","Select exact Analogue Korean RPA projection")

    def prefix(self,source,index):
        path={m.name:m for m in index.members}
        if not {RPT,*SOURCES} <= path.keys():
            fail("variant","Analogue Korean RPA misses the exact source roster members")
        rpt=path[RPT]
        if not 1 <= rpt.size <= MAX_NATIVE:
            fail("limit","Analogue Korean RPT input exceeds its byte budget")
        rpt_raw=BytesIO()
        self.native.read_member(source,index,rpt.key,rpt_raw,NATIVE)
        try:
            _, original_rows=read_pairs(rpt_raw.getvalue())
        except FormatError:
            fail("variant","Malformed original Analogue Korean RPT")
        source_keys=frozenset(sha256(row.key.encode("utf8")).hexdigest() for row in original_rows)
        cache_key=[source_keys]
        data=[]
        for key,h in SOURCES.items():
            m=path[key]
            if not 1 <= m.size <= 256*1024:
                fail("limit","Analogue actor witness exceeds native byte budget")
            out=BytesIO()
            self.native.read_member(source,index,m.key,out,NATIVE)
            raw=out.getvalue()
            if sha256(raw).hexdigest()!=h:
                fail("variant","Analogue Korean actor witness has changed")
            cache_key.append(h)
            data.append(raw)
        if self.cached and self.cached[0]==tuple(cache_key):
            return self.cached[1]
        by_alias=defaultdict(set)
        for raw in data:
            doc=self.compiled.parse(raw,{"variant":ADDED_LEGACY_VARIANT})
            for u in doc.units:
                key=sha256(u.source.rstrip().encode("utf8")).hexdigest()
                by_alias[key].add(u.speaker)
        aliases_by_source={key:next(iter(values)) for key,values in by_alias.items()
                           if key in source_keys and len(values)==1 and next(iter(values)) is not None}
        prefix=json.dumps(aliases_by_source,sort_keys=True,separators=(",",":")).encode("ascii")
        result=ENVELOPE+U32.pack(len(prefix))+prefix
        self.cached=(tuple(cache_key),result)
        return result

    def snapshot(self,source,config):
        self.validate_config(config)
        index=self.native.inspect(source,NATIVE)
        prefix=self.prefix(source,index)
        members=tuple(ArchiveMember(m.key,m.name,m.size+(len(prefix) if m.name==RPT else 0))
                      for m in index.members)
        return index,prefix,ArchiveIndex(self.codec_id,members,(index.state.index_digest,sha256(prefix).digest()))

    def inspect(self,source,config):
        return self.snapshot(source,config)[2]

    def checked(self,source,index,config):
        old,prefix,fresh=self.snapshot(source,config)
        if type(index) is not ArchiveIndex or index!=fresh or index.state!=fresh.state:
            fail("conflict","Analogue Korean projected index changed after inspection")
        return old,prefix

    def read_member(self,source,index,member_key,output,config):
        @contextmanager
        def single(_):
            yield output
        self.read_members(source,index,(member_key,),single,config)

    def read_members(self,source,index,keys,open_output,config):
        old,prefix=self.checked(source,index,config)
        rpt=next(m.key for m in old.members if m.name==RPT)
        @contextmanager
        def projected(key):
            if key!=rpt:
                with open_output(key) as output:
                    yield output
                return
            native=BytesIO()
            yield native
            with open_output(key) as output:
                self.native.output(source,output)
                self.native.write(output,prefix)
                self.native.write(output,native.getvalue())
        self.native.read_members(source,old,keys,projected,NATIVE)

    def rebuild(self,source,index,replacements,output,config):
        old,prefix=self.checked(source,index,config)
        if not isinstance(replacements,Mapping) or len(replacements)>len(old.members):
            fail("contract","Analogue Korean needs bounded replacement streams")
        plans={}
        by_key={m.key:m.name for m in old.members}
        for key,stream in replacements.items():
            name=by_key.get(key)
            if not name or name in SOURCES or aliases(stream,source) or aliases(stream,output):
                fail("variant","Invalid or immutable Analogue Korean RPA replacement source")
            if name!=RPT and (not name.startswith("block") or not name.endswith("_kr.rpyc")):
                plans[key]=stream
                continue
            size=length(stream)
            if not 1 <= size <= MAX_FORMAT_BYTES:
                fail("limit","Analogue Korean replacement exceeds format budget")
            before=BytesIO()
            self.native.read_member(source,old,key,before,NATIVE)
            requested=self.native.read(stream,0,size)
            if name==RPT:
                verify_edit(self.rpt_codec(),prefix+before.getvalue(),requested,self.rpt_format)
                plans[key]=BytesIO(requested[len(prefix):])
            else:
                verify_edit(AnalogueMessagePages(),before.getvalue(),requested,MESSAGE)
                plans[key]=BytesIO(requested)
        self.native.rebuild(source,old,plans,output,NATIVE)



class AnalogueKoreanExtendedArchive(AnalogueKoreanArchive):
    codec_id='vn_renpy_container:analogue-korean-rpa-extra-targets'
    selector={'variant': 'analogue-korean-rpa-extra-targets-v2'}
    rpt_codec=AnalogueKoreanExtendedRpt
    rpt_format=EXTRA_FORMAT
