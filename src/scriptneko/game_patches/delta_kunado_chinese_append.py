# SPDX-License-Identifier: GPL-3.0-only
"""Draft stock-relative transport for the exact Kunado Chinese append layout."""

from io import BytesIO
from types import SimpleNamespace

from plugins.vn_kirikiri.archive import MAX_ARCHIVE, MAX_MEMBER, XP3ArchiveCodec
from scriptneko.game_patches import kunado_ofl_native as xp3_layout
from scriptneko.game_patches.delta_shifted_xor import encode as stock_delta
from scriptneko.game_patches.errors import PatchError
from scriptneko.sdk import GameAssetError


DATA = 'data.xp3'
OWNER = 'profile_kunado_speakers'
PROFILES = {(OWNER+':windows-1934910-zh-cn-stock-linked','1.8.0'):'zh-CN',
            (OWNER+':windows-1934910-zh-tw-stock-linked','1.8.0'):'zh-TW'}


def locale(profile):
    result = PROFILES.get((profile.get('profile_id'),profile.get('version')))
    requested = profile.get('source_locales')
    return result if result is not None and isinstance(requested,(tuple,list)) and tuple(requested)==(result,) else None


def applies(profile,item):
    return item.get('name')==item.get('path')==DATA and locale(profile) is not None


def editor(language):
    from plugins.vn_kirikiri.kunado_chinese_text import SimplifiedChineseNativePackage, TraditionalChineseNativePackage

    return {'zh-CN':SimplifiedChineseNativePackage,'zh-TW':TraditionalChineseNativePackage}[language]()


def changed_members(codec,original,target,stock,current,checker,checkpoint):
    offset = xp3_layout.SIZE
    updated = []
    for before,after in zip(stock.members,current.members,strict=True):
        xp3_layout.require(before.key==after.key and before.name==after.name)
        if before.state.raw==after.state.raw:
            continue
        checkpoint()
        text = checker.text_format(after.name)
        image = checker.image_format(after.name)
        xp3_layout.require((text is None)!=(image is None), 'invalid_outputs')
        xp3_layout.require(len(after.state.segments)==1 and 0<after.size<=MAX_MEMBER)
        segment, = after.state.segments
        xp3_layout.require(segment.offset==offset and segment.method==0 and segment.stored==after.size
                           and segment.original==after.size and offset+after.size<=current.state.size)
        old,new = BytesIO(),BytesIO()
        codec.read_member(original,stock,before.key,old,xp3_layout.RELEASED_SCOPE)
        codec.read_member(target,current,after.key,new,xp3_layout.RELEASED_SCOPE)
        source,destination = old.getvalue(),new.getvalue()
        if text is not None:
            checker.text_edit(source,destination,*text)
        else:
            checker.image_edit(source,destination,*image)
        xp3_layout.require(after.state.raw==xp3_layout.file_chunk(after.name,offset,destination), 'output_changed')
        offset += after.size
        updated.append(after.name)
    xp3_layout.require(bool(updated) and offset==current.state.blocks[0].offset,'output_changed')
    return updated


def write(profile,item,original,target,output,checkpoint=lambda:None):
    xp3_layout.require(applies(profile,item))
    pins = item['original']
    end = item['output']
    xp3_layout.require(pins=={'size':xp3_layout.SIZE,'sha256':xp3_layout.STOCK},'source_changed')
    xp3_layout.require(xp3_layout.SIZE<end['size']<=MAX_ARCHIVE)
    codec = XP3ArchiveCodec(SimpleNamespace(check=checkpoint))
    try:
        stock,actual = xp3_layout.stable_members(codec,original,target,checkpoint)
        xp3_layout.require(actual.state.size==end['size'],'output_changed')
        changed_members(codec,original,target,stock,actual,editor(locale(profile)),checkpoint)
    except GameAssetError as fault:
        raise PatchError('invalid_outputs') from fault
    outcome = stock_delta(original,target,output,xp3_layout.SIZE,end['size'],
                          [(0,0,11),(19,19,xp3_layout.SIZE-19)],checkpoint)
    xp3_layout.require(outcome['original_sha256']==pins['sha256'],'source_changed')
    xp3_layout.require(outcome['output_sha256']==end['sha256'] and outcome['literal_bytes']==0,'output_changed')
    return outcome
