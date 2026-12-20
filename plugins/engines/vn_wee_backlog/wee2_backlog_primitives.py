# SPDX-License-Identifier: GPL-3.0-only
"""Bounded heap and JSON primitives shared with the sibling staged edition."""

import json
from scriptneko.sdk import GameAssetError


def require(condition, message):
    if not condition:
        raise GameAssetError('wee_backlog',message)


def align(value, boundary):
    return (value + boundary - 1) // boundary * boundary


def compressed_length(raw, offset):
    lead = raw[offset]
    if lead < 0x80:
        return lead,1
    if lead < 0xc0 and offset+2 <= len(raw):
        return ((lead&0x3f)<<8)|raw[offset+1],2
    if lead < 0xe0 and offset+4 <= len(raw):
        return ((lead&0x1f)<<24)|int.from_bytes(raw[offset+1:offset+4],'big'),4
    raise GameAssetError('wee_backlog','Invalid WEE user string length')


def user_text(heap, offset):
    require(0 < offset < len(heap),'WEE display token is outside the native string heap')
    count,width = compressed_length(heap,offset)
    stop = offset+width+count
    require(count >= 1 and count%2 and stop<=len(heap),'Invalid WEE native UTF-16 length')
    try:
        return heap[offset+width:stop-1].decode('utf-16le')
    except UnicodeError as exc:
        raise GameAssetError('wee_backlog','Invalid WEE native UTF-16') from exc


def new_string(text):
    require(type(text) is str and all(ord(letter)>=32 for letter in text),'WEE display names must be printable')
    try:
        utf16 = text.encode('utf-16le')
    except UnicodeError as exc:
        raise GameAssetError('wee_backlog','Use well-formed Unicode for WEE display names') from exc
    count = len(utf16)+1
    require(3 <= count <= 1025,'Use 1 to 512 UTF-16 units for a WEE display name')
    special = frozenset(range(1,9)) | frozenset(range(14,32)) | {39,45,127}
    flag = any(high or low in special for low,high in zip(utf16[::2],utf16[1::2],strict=True))
    prefix = bytes((count,)) if count < 128 else bytes((0x80 | count >> 8,count&255))
    return prefix+utf16+bytes((flag,))


def active_extent(heap):
    require(heap[:1]==b'\0','Missing WEE heap sentinel')
    offset = 1
    while offset < len(heap) and heap[offset]:
        count,width = compressed_length(heap,offset)
        require(count%2==1 and offset+width+count<=len(heap),'Invalid WEE native string extent')
        offset += width+count
    require(len(heap)-offset <= 3 and not any(heap[offset:]),'Invalid WEE alignment padding')
    return offset


def key(token):
    return f'backlog-{token&0xffffff:06x}'


def payload(values):
    return json.dumps(values,ensure_ascii=False,separators=(',',':')).encode('utf8')
