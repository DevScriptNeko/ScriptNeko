# SPDX-License-Identifier: GPL-3.0-only
"""Bounded parser for the admitted plain Ever17 MES members."""
from dataclasses import dataclass
from hashlib import sha256
from struct import iter_unpack, unpack_from


SENTINEL=0xffffffff
EXTRA={4:3,17:2,18:2}
CONTROLS=frozenset({0,1,2,3,4,8,9,10,11,15,17,18,24})


@dataclass(frozen=True)
class Record:
    row_id:int
    position:int
    stop:int
    tokens:tuple

    def name_codes(self):
        if not self.tokens or self.tokens[0][0]!=1:
            return ()
        name=[]
        for op,value in self.tokens[1:]:
            if op==2:
                return tuple(name)
            if op is not None:
                return ()
            name.append(value)
        return ()


def require(value, message):
    if not value:
        raise ValueError(message)


def scan(data):
    require(type(data) is bytes and 16<=len(data)<=1024*1024 and data[:4]==b'MES\0','MES signature or size')
    mode,count,start=unpack_from('<3I',data,4)
    require(mode==1 and count<=5000 and 16+count*8==start<=len(data),'MES native index geometry')
    rows=tuple(iter_unpack('<2I',data[16:start]))
    require(len({key for key,offset in rows})==len(rows),'Duplicate MES native record key')
    physical=sorted((offset,key) for key,offset in rows if offset!=SENTINEL)
    require(len({offset for offset,key in physical})==len(physical),'Aliased MES record offset')
    if not physical:
        require(len(data)==start,'Unowned bytes outside an empty MES index')
        return rows,()
    require(physical[0][0]==0,'Unowned leading MES record bytes')
    records=[]
    for (offset,key),(bound,_) in zip(physical,physical[1:]+[(len(data)-start,None)]):
        pos,stop=start+offset,start+bound
        require(start<=pos<stop<=len(data),'MES record outside data region')
        tokens=[]
        while pos<stop:
            tag=data[pos]
            if tag==255:
                require(pos+1==stop,'Trailing data inside a terminated MES record')
                break
            if tag>=128:
                require(pos+2<=stop,'Incomplete MES character ordinal')
                tokens.append((None,((tag-128)<<8)|data[pos+1]))
                pos+=2
                continue
            require(tag in CONTROLS,'Unknown MES control')
            end=pos+1+EXTRA.get(tag,0)
            require(end<=stop,'Incomplete MES control payload')
            tokens.append((tag,data[pos+1:end]))
            pos=end
        else:
            raise ValueError('Missing terminal control')
        records.append(Record(key,start+offset,stop,tuple(tokens)))
    return rows,tuple(records)


def pin(data):
    return sha256(data).hexdigest()


