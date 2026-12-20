# SPDX-License-Identifier: GPL-3.0-only
"""Independently parsed exact PC YPAC v2 name and size/offset directory."""
from dataclasses import dataclass
from struct import Struct

from scriptneko.sdk import GameAssetError


HEADER=Struct('<4sIII')
ENTRY=Struct('<64sII')


@dataclass(frozen=True)
class Item:
    name: str
    begin: int
    end: int


def directory(raw, data_size):
    if type(raw) is not bytes or len(raw)<HEADER.size:
        raise GameAssetError('variant','Missing exact Death Mark YPAC directory')
    signature,version,count,record_size=HEADER.unpack_from(raw)
    if (signature!=b'YPAC' or version!=2 or record_size!=ENTRY.size or not 1<=count<=4096
            or len(raw)!=HEADER.size+count*ENTRY.size):
        raise GameAssetError('variant','Unsupported Death Mark YPAC directory layout')
    entries=[]
    cursor=0
    names=set()
    for at in range(HEADER.size,len(raw),ENTRY.size):
        field,size,start=ENTRY.unpack_from(raw,at)
        name,sep,pad=field.partition(b'\0')
        if not name or not sep or any(pad) or any(c not in
                b'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-' for c in name):
            raise GameAssetError('variant','Death Mark YPAC member name or padding differs')
        value=name.decode('ascii')
        end=start+size
        if not size or start!=cursor or end>data_size or value.casefold() in names:
            raise GameAssetError('bounds','Death Mark YPAC member bounds or identity disagree')
        entries.append(Item(value,start,end))
        names.add(value.casefold())
        cursor=end
    if cursor!=data_size:
        raise GameAssetError('bounds','Death Mark YPAC directory does not close on the data fork')
    return tuple(entries)
