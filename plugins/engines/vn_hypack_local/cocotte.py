# SPDX-License-Identifier: GPL-3.0-only
"""Pure Python implementation of the HyPack method 2 block compression format."""
import struct
from bisect import bisect_right
from itertools import accumulate
from scriptneko.sdk import GameAssetError

def require(test,reason):
    if not test:raise GameAssetError('cocotte',reason)

def seed():
    # 12-bit prior for MTF ranks, including the end marker at rank 256.
    counts=[1400,640,320,240,160,120,80,64,48,40,32,24]
    for frequency,run in ((20,4),(16,4),(12,6),(8,6),(6,16),(5,16),(4,32),(3,38),(2,123)):
        counts.extend([frequency]*run)
    return counts

class Model:
    def __init__(self):
        self.refresh(seed(),36)

    def refresh(self,counts,period):
        self.interval=period
        self.limits=list(accumulate(counts))
        self.training=[1+2*(value//4) for value in counts]
        self.step,large=divmod(4096-sum(self.training),period)
        self.split=period-large
        self.tick=0

    def ranks(self,chunk,count):
        require(5<=len(chunk) and chunk[0]==0,'Bad range block prefix')
        # A leading pad byte and a 31-bit arithmetic code. Intervals are
        # half-open. The last interval absorbs the division remainder.
        start=0
        width=2**31
        window=int.from_bytes(chunk[1:5],'big')
        cursor=5
        result=bytearray()
        for i in range(count+1):
            while width<=2**23:
                require(cursor<len(chunk),'Truncated arithmetic code')
                start=(start*256)&0x7fffffff
                width*=256
                window=(window*256+chunk[cursor])&0xffffffff
                cursor+=1
            delta=((window//2)-start)&0x7fffffff
            unit=width//4096
            rank=bisect_right(self.limits,min(4095,delta//unit))
            if i==count:
                require(rank==256,f'No final marker, last symbol {rank}')
                break
            require(rank<256,f'Premature marker {i}/{count}')
            result.append(rank)
            lo=0 if not rank else self.limits[rank-1]
            width=(self.limits[rank]-lo)*unit
            start=(start+unit*lo)&0x7fffffff
            if self.tick==self.interval:
                self.refresh(self.training,min(2*self.interval,2000))
            self.training[rank]+=self.step+(self.tick>=self.split)
            self.tick+=1
        return result

def restore(ranks,alphabet):
    # Recover the last column and rotation number. Counting sort yields
    # the stable successor permutation of the cyclic suffix array.
    transformed=bytearray()
    for rank in ranks:
        if rank:
            alphabet.insert(0,alphabet.pop(rank))
        transformed.append(alphabet[0])
    row=int.from_bytes(transformed[:2],'little')
    col=transformed[2:]
    require(row<len(col),f'Rotation outside block {row}/{len(col)}')
    order=sorted(range(len(col)),key=col.__getitem__)
    output=bytearray()
    for _ in col:
        row=order[row]
        output.append(col[row])
    return output

def unpack(source,expected):
    require(type(source)is bytes and 0<expected<=16*1024**2,'Invalid decompression extent')
    model=Model()
    alphabet=list(range(256))
    pos=0
    data=bytearray()
    while pos<len(source):
        require(pos+4<=len(source),'Missing block header')
        length,n=struct.unpack_from('<HH',source,pos)
        require(0<n<=8192 and 4<length<=n+6 and pos+length<=len(source)
                and len(data)+n<=expected,'Unexpected block sizes')
        body=source[pos+4:pos+length]
        if len(body)==n+2:
            ranks=body
            model=Model()
        else:
            ranks=model.ranks(body,n+2)
        data+=restore(ranks,alphabet)
        pos+=length
    require(len(data)==expected,'Wrong expanded size')
    return bytes(data)
