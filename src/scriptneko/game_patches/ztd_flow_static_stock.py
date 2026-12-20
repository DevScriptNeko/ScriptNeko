# SPDX-License-Identifier: GPL-3.0-only
"""Compile the exact ZTD English flow profile from local stock CFSI bytes."""

from gettext import GNUTranslations
from hashlib import sha256
from io import BytesIO

from plugins.vn_zero_escape_cfsi.archive import directory
from plugins.vn_zero_escape_cfsi.english_ui_mo import MAX_BYTES as MO_LIMIT,VARIANT as MO_VARIANT,ZtdEnglishUi
from scriptneko.game_patches import ztd_static_stock
from scriptneko.game_patches.delta import ALGORITHM,CHUNK
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import hash_stream,require
from scriptneko.game_patches.shifted_stock_delta import encode,exact
from scriptneko.sdk import FormatError,GameAssetError


PROFILE = ('profile_zero_time_dilemma:windows-311240-en-cumulative-static-flow','1.6.0')
CARRIER = ztd_static_stock.CARRIER
STOCK = {'size':ztd_static_stock.STOCK_SIZE,'sha256':ztd_static_stock.STOCK}
OUTPUT_LIMIT = STOCK['size'] + 256*1024**2
CATALOG = 'locale/us.mo'
FLOW = 'db/flow.bin'
SCRIPT = 'system/glflow_detail.rtz'


def matches(profile):
    return (profile.get('profile_id'),profile.get('version')) in (PROFILE, ('profile_zero_time_dilemma:windows-311240-en-quest-actor-flow', '1.7.0'), ('profile_zero_time_dilemma:windows-311240-en-conditional-role-flow', '1.8.0'), ('profile_zero_time_dilemma:windows-311240-en-source-slots', '1.9.0'))


def validate_plan(profile,plan,extras):
    if not matches(profile):
        return
    require(not extras and len(plan['files'])==1,'invalid_outputs')
    original, = plan['files']
    require(original['name']==original['path']==CARRIER,'invalid_outputs')
    require({key:original[key] for key in STOCK}==STOCK,'source_changed')


def member(stream,base,slot,limit):
    require(0<slot.size<=limit,'output_changed')
    return exact(stream,base+slot.offset,slot.size)


def language_scope(original,before,target,after,base):
    from plugins.vn_zero_escape_cfsi.flow_fallback import (BASE_BYTES,FORMAT_VARIANT,KEY_PIN,KEYS_BYTES,MAGIC,
                                                          MAX_LENGTH,SCRIPT_PIN,ZtdFlowFallback)

    previous_script = member(original,base,before[SCRIPT],MO_LIMIT)
    require(sha256(previous_script).hexdigest()==SCRIPT_PIN
            and member(target,base,after[SCRIPT],MO_LIMIT)==previous_script,'output_changed')
    original_mo = member(original,base,before[CATALOG],MO_LIMIT)
    new_mo = member(target,base,after[CATALOG],MO_LIMIT)
    original_messages = GNUTranslations(BytesIO(original_mo))
    new_messages = GNUTranslations(BytesIO(new_mo))
    keys = b''.join(sorted(sha256(value.encode('utf-8')).digest() for value in original_messages._catalog))
    require(len(keys)==KEYS_BYTES and sha256(keys).hexdigest()==KEY_PIN
            and new_messages._catalog.keys()==original_messages._catalog.keys(),'output_changed')

    # The canonical existing MO editor preserves metadata, native key strings,
    # directory and hash-table ordering and every guide-button control.
    mo = ZtdEnglishUi()
    mo_config = {'variant':MO_VARIANT}
    old_mo,current_mo = (mo.parse(raw,mo_config) for raw in (original_mo,new_mo))
    require(tuple(unit.key for unit in old_mo.units)==tuple(unit.key for unit in current_mo.units),'output_changed')
    translated = {new.key:new.source for old,new in zip(old_mo.units,current_mo.units,strict=True) if old.source!=new.source}
    require(mo.render(old_mo,translated,mo_config)==new_mo,'output_changed')

    flow_limit = BASE_BYTES + 4*(MAX_LENGTH+3)
    old,new = (member(stream,base,index[FLOW],flow_limit) for stream,index in ((original,before),(target,after)))
    codec = ZtdFlowFallback()
    config = {'variant':FORMAT_VARIANT}
    prior,current = (codec.parse(MAGIC+keys+raw,config) for raw in (old,new))
    updates = {new.key:new.source for old,new in zip(prior.units,current.units,strict=True) if old.source!=new.source}
    require(codec.render(prior,updates,config)==MAGIC+keys+new
            and all(unit.source not in new_messages._catalog for unit in current.units),'output_changed')
    return {'changed_flow_entry_count':len(updates),'changed_gettext_value_count':len(translated)}


def supports(name):
    return (name in {FLOW,CATALOG} or name.casefold().endswith(('.dds','.png'))
            or name.startswith('font/') and name.endswith('.bft')
            or name.startswith('locale/s') and name.endswith('.bin'))


def spans(original,target,limit,check):
    try:
        before,base,_ = directory(original)
        after,next_base,_ = directory(target)
    except GameAssetError as error:
        raise PatchError('invalid_outputs') from error
    require(base==next_base and [(row.name,row.record) for row in before]==[(row.name,row.record) for row in after],
            'invalid_outputs')
    edits,append = [],[]
    start = STOCK['size']
    for stock,edited in zip(before,after,strict=True):
        if (stock.offset,stock.size)==(edited.offset,edited.size):
            continue
        size = edited.size
        destination = base+edited.offset
        require(supports(stock.name) and 0<size and start<=destination<=limit-size,'invalid_outputs')
        edits.append(stock.record)
        append.append((destination,size))
    require(edits,'invalid_outputs')
    end = start
    for position,length in sorted(append):
        gap = position-end
        require(0<=gap<=15 and not any(exact(target,end,gap)),'output_changed')
        end = position+length
    require(end==limit,'output_changed')

    copies,previous = [],0
    for offset in sorted(edits):
        if offset>previous:
            copies.append((previous,previous,offset-previous))
        previous = offset+8
    require(previous<=base<=start,'invalid_outputs')
    copies.append((previous,previous,start-previous))
    for left,right,length in copies:
        for offset in range(0,length,CHUNK):
            check()
            count = min(CHUNK,length-offset)
            require(exact(original,left+offset,count)==exact(target,right+offset,count),'output_changed')
    try:
        scope = language_scope(original,{item.name:item for item in before},target,{item.name:item for item in after},base)
    except (FormatError,GameAssetError,KeyError,OSError,ValueError,TypeError) as error:
        raise PatchError('output_changed') from error
    return tuple(copies),scope


def write(profile,item,original,target,wire,checkpoint=None,progress=None):
    require(matches(profile) and item['name']==item['path']==CARRIER
            and item['payload']['algorithm']==ALGORITHM,'invalid_outputs')
    require(item['original']==STOCK,'source_changed')
    updated = item['output']
    require(STOCK['size']<updated['size']<=OUTPUT_LIMIT,'invalid_outputs')
    check = checkpoint or (lambda:None)
    original.seek(0)
    require(hash_stream(original,STOCK['size'],check)==STOCK,'source_changed')
    target.seek(0)
    require(hash_stream(target,updated['size'],check)==updated,'output_changed')
    copies,scope = spans(original,target,updated['size'],check)
    result = encode(original,target,wire,STOCK['size'],updated['size'],copies,check)
    require((result['original_sha256'],result['output_sha256'],result['literal_bytes'])
            ==(STOCK['sha256'],updated['sha256'],0),'output_changed')
    if progress:
        progress(updated['size'])
    return result | scope
