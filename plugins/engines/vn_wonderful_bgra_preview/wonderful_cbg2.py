# SPDX-License-Identifier: GPL-3.0-only
"""Bounded CBG2 coefficient decoding; native promotion is a separate contract.

Public mathematical/format facts: MIT GARbro ImageCBG.cs, pinned
9d13e023a2116fb04f5295ddd9c8b0d5568508b5. No game code or resources included.
The private upstream comparison harness is not part of this provider.
"""
import math
import struct
from functools import reduce
from operator import xor
import numpy as np
from .cbg1 import MAGIC, MAX_BYTES, MAX_PIXELS, _represent, _integer, fail


def tree(weights, *, singleton_ac=False):
    count = len(weights)
    if singleton_ac and count==176 and weights[0] and not any(weights[1:]):
        if weights[0]>0xffffffff:
            fail('compression','CBG2 AC weight is outside its bounded alphabet')
        # Native one-leaf AC tree: bit 0 is the end marker. Bit 1 has no leaf.
        return tuple(range(count))+((0,-1),),count,((0,1),)*512+(None,)*512
    if count not in (16, 176) or sum(bool(w) for w in weights) < 2 or sum(weights) > 0xffffffff:
        fail('compression', 'CBG2 Huffman weights are outside their bounded alphabet')
    nodes, active = list(range(count)), {i:w for i,w in enumerate(weights) if w}
    while len(active) > 1:
        children = []
        for ordinal in range(2):
            first = min(active)
            candidates = [first] + [i for i in active if i >= max(first + 1, ordinal + 1)]
            selected = min(candidates, key=lambda i:(active[i],i))
            children.append(selected)
            del active[selected]
        value = sum(weights[i] for i in children)
        weights.append(value)
        active[len(nodes)] = value
        nodes.append(tuple(children))
    root = next(iter(active))
    lookup = [None] * 1024
    pending = [(root,0,0)]
    while pending:
        node, code, depth = pending.pop()
        if depth > 32:fail('limit', 'CBG2 Huffman depth exceeds32')
        if type(nodes[node]) is int:
            if depth <= 10:
                start=code << (10-depth)
                lookup[start:start+(1<<(10-depth))]=[(nodes[node],depth)]*(1<<(10-depth))
        else:
            pending.append((nodes[node][1],code*2+1,depth+1))
            pending.append((nodes[node][0],code*2,depth+1))
    return tuple(nodes),root,tuple(lookup)


class Bits:
    def __init__(self, raw):
        self.raw, self.position = raw, 0

    def read(self, count):
        if not 0 <= count <= 16 or self.position + count > len(self.raw)*8:
            fail('truncated', 'CBG2 coefficient bits are truncated')
        if not count:return 0
        byte, bit = divmod(self.position,8)
        n=(bit+count+7)//8
        value=int.from_bytes(self.raw[byte:byte+n],'big')
        self.position += count
        return (value >> (n*8-bit-count)) & ((1<<count)-1)

    def symbol(self, huffman):
        nodes,root,lookup=huffman
        if self.position+10<=len(self.raw)*8:
            old=self.position;value=self.read(10);hit=lookup[value]
            if hit is not None:
                self.position=old+hit[1]
                return hit[0]
            self.position=old
        node=root
        while type(nodes[node]) is not int:
            node=nodes[node][self.read(1)]
            if node<0:
                fail('compression','The sole CBG2 AC end marker requires a zero bit')
        return nodes[node]

    def align(self):
        pad=(-self.position)%8
        if self.read(pad):fail('compression','CBG2 nonzero coefficient alignment padding')


def amplitude(reader, bits):
    value=reader.read(bits)
    return value if not bits or value >= (1<<(bits-1)) else value-((1<<bits)-1)


def butterfly(values, axis):
    """Vectorized float32 AAN inverse transform, no coefficient quantization."""
    v=np.moveaxis(values,axis,0)
    a,b=v[0]+v[4],v[0]-v[4]
    c=v[2]+v[6]
    d=(v[2]-v[6])*np.float32(1.414213562)-c
    e0,e3,e1,e2=a+c,a-c,b+d,b-d
    p,q=v[1]+v[7],v[1]-v[7]
    r,s=v[5]+v[3],v[5]-v[3]
    o0=p+r
    z=(p-r)*np.float32(1.414213562)
    t=(s+q)*np.float32(1.847759065)
    u=np.float32(1.082392200)*q-t
    o1=(-np.float32(2.613125930)*s+t)-o0
    o2=z-o1
    o3=u+o2
    out=np.stack((e0+o0,e1+o1,e2+o2,e3-o3,e3+o3,e2-o2,e1-o1,e0-o0),axis=0)
    return np.moveaxis(out,0,axis)


def spatial(coefficients,quantization):
    factors=[1]+[math.sqrt(2)*math.cos(i*math.pi/16) for i in range(1,8)]
    scale=np.outer(factors,factors).astype(np.float32)
    # The native format's rounded terminal normalization constant.
    scale[7,7]=np.float32(0.07612047)
    values=coefficients.astype(np.float32)*(quantization*scale)
    values=butterfly(butterfly(values,-2),-1)
    integer=128+(np.trunc(values).astype(np.int32)>>3)
    return np.where(integer<=0,0,np.where(integer<=255,integer,np.where(integer<384,255,0))).astype(np.float32)


def native(raw, check=lambda:None, *, padded=False, singleton_ac=False):
    check()
    if type(raw) is not bytes or not 180 <= len(raw) <= MAX_BYTES or raw[:16]!=MAGIC or raw[46:48]!=b'\x02\0':
        fail('variant','Select the bounded native CBG2 source')
    visible_width,visible_height,bpp=struct.unpack_from('<HHI',raw,16)
    width,height=visible_width,visible_height
    if padded:
        if not visible_width or not visible_height:
            fail('variant','CBG2 visible dimensions cannot be empty')
        width,height=(width+7)&-8,(height+7)&-8
    if not (1<=width<=8192 and 1<=height<=8192 and width*height<=MAX_PIXELS and width%8==height%8==0 and bpp==32):
        fail('limit','CBG2 source requires bounded aligned BGRA32 geometry')
    if struct.unpack_from('<I',raw,32)[0]!=0 or struct.unpack_from('<I',raw,40)[0]!=132:
        fail('variant','CBG2 metadata is outside the explicit132-byte variant')
    table=_represent(raw[48:180],struct.unpack_from('<I',raw,36)[0],encode=False)
    if sum(table)&255!=raw[44] or reduce(xor,table,0)!=raw[45]:
        fail('checksum','CBG2 represented metadata failed its checksums')
    if not all(table[:128]) or struct.unpack_from('<I',table,128)[0]!=180:
        fail('variant','CBG2 zero quantizer or metadata pointer is unqualified')
    quantizers=np.frombuffer(table[:128],np.uint8).reshape(2,1,8,8).astype(np.float32)
    quantization=quantizers[[0,1,1]]
    at=180;trees=[]
    for count in (16,176):
        weights=[]
        for _ in range(count):value,at=_integer(raw,at);weights.append(value)
        trees.append(tree(weights,singleton_ac=singleton_ac))
    rows=height//8;table_end=at+(rows+1)*4
    if table_end>len(raw):fail('truncated','CBG2 native row index is truncated')
    offsets=tuple(v+180 for v in struct.unpack_from('<'+'I'*(rows+1),raw,at))
    if offsets[0]!=table_end or any(not table_end<=a<=b<=len(raw) for a,b in zip(offsets,offsets[1:])):
        fail('address','CBG2 native row offsets are invalid')
    output=np.empty((height,width,4),dtype=np.uint8);output[:,:,3]=255
    zigzag=tuple(sorted(range(64),key=lambda i:((i//8+i%8),i//8 if (i//8+i%8)%2 else i%8)))
    skip=((width//8)+7)//8
    for row in range(rows):
        check();start=offsets[row]+skip;stop=offsets[row+1]
        block=raw[start:stop]
        if len(block)<1:fail('truncated','CBG2 row stream is missing')
        count,pos=_integer(block,0)
        if count!=width*8*3:fail('compression','CBG2 coefficient row count differs from geometry')
        # In the public V2 reader the last color row's byte-availability guard
        # can see the following alpha stream. Admit one lookahead byte for that
        # guard, but require every consumed coefficient bit to stay inside the
        # native color-row extent. Alpha bytes never become color coefficients.
        lookahead=raw[stop:stop+1] if row==rows-1 else b''
        reader=Bits(block[pos:]+lookahead);native_bits=(len(block)-pos)*8
        coeff=np.zeros((count//64,64),dtype=np.int16);acc=0
        for i in range(count//64):
            category=reader.symbol(trees[0]);acc+=amplitude(reader,category)
            if not -32768<=acc<=32767:fail('compression','CBG2 DC coefficient overflow')
            coeff[i,0]=acc
        reader.align()
        for i in range(count//64):
            position=1
            while position<64:
                # The public V2 row contract is byte-bounded, including its
                # last cached byte: it stops entering AC tokens once all row
                # bytes have been fetched, even if that byte retains bits.
                # Only the final coefficient block can reach this boundary.
                if (reader.position+7)//8>=len(reader.raw):
                    break
                code=reader.symbol(trees[1])
                if code==0:break
                if code==15:
                    position+=16
                    if position>64:fail('compression','CBG2 AC zero run exceeds its block')
                    continue
                position+=code&15
                if position>=64:fail('compression','CBG2 AC coefficient exceeds its block')
                coeff[i,zigzag[position]]=amplitude(reader,code>>4);position+=1
        if reader.position>native_bits:fail('address','CBG2 coefficient consumed bytes outside its native row')
        if (reader.position+7)//8==len(reader.raw):
            reader.position=len(reader.raw)*8
        else:
            reader.align()
        if any(reader.raw[reader.position//8:native_bits//8]):fail('trailing','CBG2 row has unconsumed nonzero data')
        planes=spatial(coeff.reshape(3,width//8,8,8),quantization).transpose(0,2,1,3).reshape(3,8,width)
        y,cb,cr=planes
        red=y+np.float32(1.402)*cr-np.float32(178.956)
        green=y-np.float32(.34414)*cb-np.float32(.71414)*cr+np.float32(135.95984)
        blue=y+np.float32(1.772)*cb-np.float32(226.316)
        output[row*8:row*8+8,:,:3]=np.stack((red,green,blue),axis=-1).clip(0,255).astype(np.uint8)
    alpha=raw[offsets[-1]:]
    if len(alpha)<4:fail('truncated','CBG2 alpha marker is missing')
    flag=struct.unpack_from('<I',alpha)[0]
    if flag not in (0,1):fail('variant','Unknown CBG2 alpha transport marker')
    if flag==1:
        result=output[:,:,3].reshape(-1);src=4;dst=0;control=0;bits=0
        while dst<len(result):
            if not bits:
                if src>=len(alpha):fail('truncated','CBG2 alpha controls are truncated')
                control=alpha[src];src+=1;bits=8
            copied=control&1;control>>=1;bits-=1
            if copied:
                if src+2>len(alpha):fail('truncated','CBG2 alpha backreference is truncated')
                value=struct.unpack_from('<H',alpha,src)[0];src+=2;x=value&63;y=(value>>6)&7
                x=x-64 if x>31 else x;y=y-8 if y else 0;length=(value>>9)+3;origin=dst+x+y*width
                if not 0<=origin<dst or dst+length>len(result):fail('address','CBG2 alpha history reference is invalid')
                for _ in range(length):result[dst]=result[origin];dst+=1;origin+=1
            else:
                if src>=len(alpha):fail('truncated','CBG2 alpha literal is missing')
                result[dst]=alpha[src];src+=1;dst+=1
        if any(alpha[src:]):fail('trailing','CBG2 alpha stream has unconsumed nonzero bytes')
    elif any(alpha[4:]):fail('trailing','CBG2 opaque-alpha stream has unexpected data')
    check()
    return width,height,output.tobytes()
