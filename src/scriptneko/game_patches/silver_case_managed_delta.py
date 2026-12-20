# SPDX-License-Identifier: GPL-3.0-only
"""Use the existing v2 stock-relative installer encoding for the exact managed carrier."""

from gzip import GzipFile
from hashlib import sha256
from struct import pack

from scriptneko.sdk import GameAssetError

from .delta import BLOCK, MAGIC, _check, _xor
from .errors import PatchError
from plugins.vn_unity_container.silver_case_managed_ui import (
    CARRIER, HEADER, MAX_NATIVE, META, STOCK_SHA, STOCK_SIZE, inspect_native,
)


PROFILE = ('profile_the_silver_case:windows-steam-managed-ui','2.1.0')
OLD_META_SIZE = 1_223_732


def requires_silver_case_managed_delta(profile,name,path):
    if (profile.get('profile_id'),profile.get('version')) not in (PROFILE,('profile_the_silver_case:windows-steam-managed-ui-prepared-english-movies', '2.2.0'),('profile_the_silver_case:windows-steam-managed-ui-prepared-english-and-shared-moon', '2.3.0'),('profile_the_silver_case:windows-steam-managed-ui-prepared-bilingual-and-title-movies', '2.6.0'),('profile_the_silver_case:windows-steam-optional-crunch-and-direct-movies', '2.7.0'),('profile_the_silver_case:windows-steam-optional-direct-and-typed-opening-movies', '2.8.0')) or CARRIER not in (name,path):
        return False
    if name != CARRIER or path != CARRIER:
        raise PatchError('invalid_outputs')
    return True


def regions(size):
    if size == STOCK_SIZE:
        return ((0,STOCK_SIZE),)
    # Metadata starts with the old ECMA tables, strings and user strings. Its
    # end remains positioned against the old blob and GUID, even when #US grew.
    tail = 2*BLOCK
    emitted_metadata_size = size-STOCK_SIZE-HEADER
    return ((0,BLOCK),(BLOCK-HEADER,STOCK_SIZE+HEADER-BLOCK),
            (META,emitted_metadata_size-tail),(META+OLD_META_SIZE-tail,tail))


def blocks(start,length):
    while length>=2*BLOCK:
        yield start,BLOCK
        start += BLOCK
        length -= BLOCK
    if length<BLOCK:
        raise PatchError('invalid_outputs')
    yield start,length


def encode_silver_case_managed_delta(original,target,output,*,original_size,output_size,checkpoint=None,progress=None):
    if original_size!=STOCK_SIZE or not STOCK_SIZE<=output_size<=MAX_NATIVE:
        raise PatchError('invalid_outputs')
    _check(checkpoint)
    stock = original.read(STOCK_SIZE+1)
    if len(stock)!=STOCK_SIZE or sha256(stock).hexdigest()!=STOCK_SHA:
        raise PatchError('source_changed')
    _check(checkpoint)
    changed = target.read(output_size+1)
    if len(changed)!=output_size:
        raise PatchError('output_changed')
    try:
        inspected,_ = inspect_native(changed)
    except GameAssetError as exc:
        raise PatchError('output_changed') from exc
    if inspected!=stock:
        raise PatchError('source_changed')

    offset = 0
    with GzipFile(fileobj=output,mode='wb',compresslevel=6,mtime=0,filename='') as stream:
        stream.write(MAGIC+pack('<QQ',STOCK_SIZE,output_size))
        for start,length in regions(output_size):
            for source_at,count in blocks(start,length):
                _check(checkpoint)
                if source_at+count>STOCK_SIZE or offset+count>output_size:
                    raise PatchError('invalid_outputs')
                previous = stock[source_at:source_at+count]
                current = changed[offset:offset+count]
                if count==BLOCK and previous==current:
                    stream.write(b'C'+pack('<QI',source_at,count))
                else:
                    stream.write(b'X'+pack('<QI',source_at,count))
                    stream.write(_xor(previous,current))
                offset += count
                if progress:
                    progress(offset)
        if offset!=output_size:
            raise PatchError('invalid_outputs')
        stream.write(b'E')
    return {'original_sha256':STOCK_SHA,'output_sha256':sha256(changed).hexdigest()}
