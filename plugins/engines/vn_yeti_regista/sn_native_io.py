# SPDX-License-Identifier: GPL-3.0-only
"""Clean bounded stream functions for the self-contained SN engine package."""
from scriptneko.sdk import GameAssetError


def size(stream):
    position=stream.tell()
    end=stream.seek(0,2)
    stream.seek(position)
    return end


def read(stream,start,amount):
    stream.seek(start)
    value=stream.read(amount)
    if type(value) is not bytes or len(value)!=amount:
        raise GameAssetError('truncated','Incomplete local Root Double stream')
    return value


def write(stream,data):
    if stream.write(data)!=len(data):
        raise GameAssetError('stream','Incomplete local Root Double output')
