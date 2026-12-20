# SPDX-License-Identifier: GPL-3.0-only
"""LOOPERS 1920 font PAKs with immutable metrics and synchronized duplicate atlas."""
from collections import Counter
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import re
from struct import unpack_from

from scriptneko.sdk import ArchiveIndex,ArchiveMember

from .archive import LucaPakCodec,_Entry,_Snapshot,_fail,_length,_aliases,_same
from .loopers_pak import LoopersPak

ID="vn_luca:loopers-font-pak"
CONFIG={"variant":"loopers-indexed-font-native-v1"}
SHAPES={(1,92):(76,16),(2001,52):(39,13)}
NAMES=re.compile(r"(?:zc_)?info[0-9]{2}")
PREFIX=1042
RAW_LIMIT=64*1024**2
ARCHIVE_LIMIT=2*1024**3


class _LoopersFontPhysical(LoopersPak):
    codec_id=ID

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            _fail("config","Select original LOOPERS indexed font archive")

    def inspect(self,source,config):
        self.validate_config(config)
        size=_length(source)
        if not 2048<size<=ARCHIVE_LIMIT:
            _fail("limit","LOOPERS font source exceeds native budget")
        header=self._read(source,0,2048)
        start, count, base, block, subdir, a,b,c=unpack_from("<8I",header)
        shape=SHAPES.get((base,count))
        names_at,=unpack_from("<I",header,36)
        if (shape is None or (start,block)!=(2048,2048) or any((subdir,a,b,c))
                or header[32:36]!=b"\0\x06\0\0" or names_at!=40+count*8):
            _fail("variant","LOOPERS font archive native directory shape changed")
        members=[]
        names=[]
        kinds=Counter()
        at=names_at
        raw_items=[]
        for ordinal in range(count):
            self._check()
            end=header.find(b"\0",at)
            if end<=at or end-at>96:
                _fail("variant","LOOPERS font name is not bounded")
            try:
                name=header[at:end].decode("utf8")
            except UnicodeError:
                _fail("variant","LOOPERS font name must be UTF-8")
            if any(not ch.isprintable() or ch in "/\\:" for ch in name):
                _fail("variant","LOOPERS font name has unexpected control data")
            at=end+1
            units,length=unpack_from("<II",header,40+ordinal*8)
            offset=units*2048
            if not 2048<=offset<size or not 1<=length<=min(size-offset,RAW_LIMIT):
                _fail("bounds","Unexpected LOOPERS font placement")
            names.append(name)
            head=self._read(source,offset,min(length,PREFIX))
            atlas=head[:4]==b"CZ2\0"
            if atlas:
                if length<PREFIX+12:
                    _fail("bounds","LOOPERS CZ2 atlas bytes are truncated")
                width,height,depth=unpack_from("<HHH",head,8)
                if (head[4:8]!=b"\x12\0\0\0" or depth!=8
                        or not 1<=width<=6144 or not 1<=height<=3816
                        or any(len(set(head[18+j::4]))!=1 for j in range(3))):
                    _fail("variant","LOOPERS CZ2 atlas geometry or palette changed")
            elif not NAMES.fullmatch(name):
                _fail("variant","Unqualified LOOPERS font metadata member")
            ident=ordinal+base
            if base==1 and ident in (91,92):
                family="duplicate"
            else:
                family="cz2-font" if atlas else "metrics"
            kinds["atlas" if atlas else "metrics"]+=1
            key=f"member-{ordinal:06d}"
            raw_items.append((name,atlas,offset,length))
            members.append(ArchiveMember(key,f"{family}/{ident:04d}-{name}",length,
                                         _Entry(offset,length,ordinal,ident)))
        occupied=sorted((offset,offset+length) for _,_,offset,length in raw_items)
        if any(first[1]>second[0] for first,second in zip(occupied,occupied[1:])):
            _fail("bounds","LOOPERS font placements overlap")
        if any(header[at:]) or tuple(kinds[k]for k in ("atlas","metrics"))!=shape:
            _fail("variant","LOOPERS font member count or padding changed")
        repeated={name:amount for name,amount in Counter(names).items() if amount!=1}
        if base==1:
            if sorted(repeated.values())!=[2,2]:
                _fail("variant","LOOPERS duplicate font pairs changed")
            for i,j in ((11,90),(26,91)):
                first,second=raw_items[i],raw_items[j]
                if first[:2]!=second[:2] or first[3]!=second[3] or self._read(source,first[2],first[3])!=self._read(source,second[2],second[3]):
                    _fail("variant","LOOPERS duplicate font pairs must remain byte-identical")
        elif repeated:
            _fail("variant","Unexpected duplicated LOOPERS ZC font members")
        values=tuple(members)
        return ArchiveIndex(ID,values,_Snapshot(size,header,sha256(header).digest(),2048,6,False,values,40,None))

    def rebuild(self,source,index,replacements,output,config):
        canonical=self._checked(source,index,config)
        if not isinstance(replacements,Mapping) or len(replacements)>len(canonical.members):
            _fail("contract","LOOPERS font replacements must be bounded")
        changes={}
        total_payload=0
        for key,replacement in replacements.items():
            member=canonical.member(key)
            if not member.name.startswith("cz2-font/") or _aliases(source,replacement) or _aliases(output,replacement):
                _fail("variant","Font metrics and duplicate mirrors remain immutable")
            size=_length(replacement)
            if not PREFIX+12<=size<=RAW_LIMIT:
                _fail("bounds","LOOPERS font atlas replacement exceeds its bounds")
            total_payload+=(size+2047)*(2 if member.state.native_id==27 else 1)
            if canonical.state.size+total_payload+2047>ARCHIVE_LIMIT:
                _fail("bounds","LOOPERS font atlas replacements exceed the archive budget")
            original=self._read(source,member.state.offset,PREFIX)
            if self._read(replacement,0,PREFIX)!=original:
                _fail("variant","LOOPERS font atlas header and native palette must remain fixed")
            changes[key]=replacement
            if member.state.native_id==27:
                mirror=next(m for m in canonical.members if m.state.native_id==92)
                changes[mirror.key]=replacement
        return LucaPakCodec.rebuild(self,source,index,changes,output,config)


class LoopersFontArchive(LoopersPak):
    codec_id=ID

    def __init__(self,cancellation=None):
        super().__init__(cancellation)
        self.physical=_LoopersFontPhysical(cancellation)

    def validate_config(self,config):
        self.physical.validate_config(config)

    @staticmethod
    def _visible(full):
        # The writer synchronizes the exact physical aliases, while the host
        # verifies one public editable member per unique shared glyph atlas.
        members=tuple(m for m in full.members if m.state.native_id!=92)
        return ArchiveIndex(ID,members,replace(full.state,members=members))

    def inspect(self,source,config):
        return self._visible(self.physical.inspect(source,config))

    def rebuild(self,source,index,replacements,output,config):
        logical=self._checked(source,index,config)
        full=self.physical.inspect(source,config)
        if not _same(logical,self._visible(full)):
            _fail("conflict","LOOPERS font directory changed before rebuild")
        if not isinstance(replacements,Mapping) or not set(replacements)<={m.key for m in logical.members}:
            _fail("contract","LOOPERS font replacement names a nonpublic native member")
        return self.physical.rebuild(source,full,replacements,output,config)
