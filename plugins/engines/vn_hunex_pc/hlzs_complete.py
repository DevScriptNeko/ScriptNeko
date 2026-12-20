# SPDX-License-Identifier: GPL-3.0-only
"""Separate enlarged HLZS route for qualified native texture promotion.

Uses this project's existing ring decoder; old 64 MiB routes are unchanged.
Native header opaque bytes and trailing padding are retained on rebuild.
"""
from .hlzs import HEAD,DATA,expand_stream,accelerator,fail

MAX_BYTES=256*1024**2


def unpack(raw, expected, *, prefix=None):
    if type(raw)is not bytes or not DATA<=len(raw)<=MAX_BYTES:
        fail('bounds','Complete HLZS member exceeds its separate256MiB bound')
    magic,version,stored,expanded=HEAD.unpack_from(raw)
    if(magic!=b'HLZS' or version!=0x1000 or expanded!=expected
            or not 1<=expanded<=MAX_BYTES or not 1<=stored<=len(raw)-DATA):
        fail('variant','Unknown complete HLZS native layout')
    if prefix is not None and(type(prefix)is not int or prefix<1):
        fail('bounds','Invalid bounded HLZS prefix')
    size=expanded if prefix is None else min(expanded,prefix)
    packed=raw[DATA:DATA+stored]
    fast=accelerator()if size>=4096 else None
    if fast:
        np,decode=fast
        output=np.empty(size,dtype=np.uint8)
        consumed=decode(np.frombuffer(packed,dtype=np.uint8),output,np.zeros(4096,dtype=np.uint8),prefix is not None)
        result=output.tobytes()
    else:
        output=bytearray(size)
        consumed=expand_stream(packed,output,bytearray(4096),prefix is not None)
        result=bytes(output)
    if consumed<0 or(prefix is None and consumed!=stored):
        fail('bounds','Complete HLZS stream does not fill its declared member')
    return result


def encoded_size(raw, original):
    if type(raw)is not bytes or not 1<=len(raw)<=MAX_BYTES or type(original)is not bytes or len(original)<DATA:
        fail('bounds','Complete HLZS replacement exceeds its separate256MiB bound')
    magic,version,stored,expanded=HEAD.unpack_from(original)
    if magic!=b'HLZS' or version!=0x1000 or not 1<=stored<=len(original)-DATA or not 1<=expanded<=MAX_BYTES:
        fail('variant','Unknown original complete HLZS template')
    groups,tail=divmod(len(raw),8)
    length=len(raw)+groups+bool(tail)
    trailer=original[DATA+stored:]
    if DATA+length+len(trailer)>MAX_BYTES:
        fail('limit','Complete native literal HLZS output exceeds256MiB')
    return DATA+length+len(trailer)


def pack_chunks(raw, original):
    """Literal native encoding in <=4.5MiB pieces, below SDK write bounds."""
    encoded_size(raw,original)
    groups,tail=divmod(len(raw),8)
    length=len(raw)+groups+bool(tail)
    stored=HEAD.unpack_from(original)[2]
    yield HEAD.pack(b'HLZS',0x1000,length,len(raw))+original[16:DATA]
    for start in range(0,groups*8,4*1024**2):
        source=raw[start:min(start+4*1024**2,groups*8)]
        count=len(source)//8;payload=bytearray(count*9)
        payload[0::9]=b'\xff'*count
        for column in range(8):payload[column+1::9]=source[column::8]
        yield bytes(payload)
    if tail:yield bytes(((1<<tail)-1,))+raw[groups*8:]
    trailer=original[DATA+stored:]
    if trailer:yield trailer


def pack(raw, original):
    return b''.join(pack_chunks(raw,original))
