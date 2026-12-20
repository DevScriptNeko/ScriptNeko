# SPDX-License-Identifier: GPL-3.0-only
"""Installer transport for exact, fixed-length, uncompressed clear indexed GYU only."""

from hashlib import sha256
from io import BytesIO

from scriptneko.sdk import GameAssetError

from . import delta, shifted_stock_delta, short_stock_delta
from .errors import PatchError
from .fixed_gyu_scope import FILES


CODEC = 'vn_exhibit_clear_gyu:fixed-palette'
VERSION = '1.0.0'
PROFILES = {f'profile_exhibit_clear_gyu:windows-steam-{app}-plain-indexed-gyu':app for app in FILES}


def selected(profile):
    return PROFILES.get(profile.get('profile_id')) if profile.get('version') == VERSION else None


def validate_plan(app, plan, extras, registry):
    files = plan.get('files',())
    if registry is None or extras or not files:
        raise PatchError('invalid_outputs')
    for row in files:
        scope = FILES[app].get(row.get('name'))
        if scope is None or row['name'] != row.get('path') or (row.get('size'),row.get('sha256')) != scope[:2]:
            raise PatchError('invalid_outputs')


def algorithm(app, name, original, result):
    if original == result:
        return delta.ALGORITHM
    size = original['size']
    if FILES[app][name][2]!='0100' or result['size']!=size:
        raise PatchError('invalid_outputs')
    return short_stock_delta.ALGORITHM if size<delta.BLOCK else delta.ALGORITHM


def encode(app, item, source, target, writer, registry, checkpoint, progress):
    name, size = item['name'], item['original']['size']
    assert item['payload']['algorithm'] == algorithm(app,name,item['original'],item['output'])
    check = checkpoint or (lambda: None)
    check()
    before, after = source.read(size+1), target.read(size+1)
    source_hash, target_hash = sha256(before).hexdigest(), sha256(after).hexdigest()
    if len(before)!=size or source_hash!=FILES[app][name][1]:
        raise PatchError('source_changed')
    if len(after)!=size or target_hash!=item['output']['sha256']:
        raise PatchError('output_changed')
    config = {'app_id':app,'member':name}
    try:
        original = registry.decode(CODEC,before,config,version=VERSION)
        approved = registry.decode(CODEC,after,config,version=VERSION)
        frame, = approved.frames
        if registry.encode(original,{frame.frame_id:frame.png},config,version=VERSION)!=after:
            raise PatchError('output_changed')
    except GameAssetError as error:
        raise PatchError('output_changed') from error
    check()
    if size<delta.BLOCK:
        writer.write(short_stock_delta.encode(before,after))
    else:
        # Header bytes are stable, so even a fully revised raster has a known unchanged anchor.
        common = [(0,0,8)] + [(pos,pos,delta.BLOCK) for pos in range(delta.BLOCK,size-delta.BLOCK+1,delta.BLOCK)
                               if before[pos:pos+delta.BLOCK]==after[pos:pos+delta.BLOCK]]
        shifted_stock_delta.encode(BytesIO(before),BytesIO(after),writer,size,size,common,check)
    if progress:
        progress(size)
    return dict(original_sha256=source_hash,output_sha256=target_hash,literal_bytes=0)
