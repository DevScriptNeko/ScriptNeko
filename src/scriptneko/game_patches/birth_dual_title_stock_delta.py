# SPDX-License-Identifier: GPL-3.0-only
"""Encode a canonical Birth caption export as verified stock copies and XOR."""

from struct import unpack

from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.errors import PatchError


PROFILE = ('profile_birth_me_code_localization:windows-steam-1249260-vngen-en-dual-flowchart-labels','1.9.5')
STOCK = {'size':772416870, 'sha256':'75c93fb237e0c857925b76c830848ce4239079b81095e9d6c1d7b0aac7f74af2'}


def matches(profile, name, path):
    return (profile.get('profile_id'),profile.get('version')) == PROFILE and name == path == 'data.win'


def need(condition):
    if not condition:
        raise PatchError('invalid_outputs')


def exclude(start, stop, shift, holes):
    cursor = start
    result = []
    for left,right in sorted(holes):
        need(cursor <= left < right <= stop)
        if cursor < left:
            result.append((cursor,cursor+shift,left-cursor))
        cursor = right
    if cursor < stop:
        result.append((cursor,cursor+shift,stop-cursor))
    return result


def qualify_text(codec, config, baseline_bytes, changed_bytes):
    old,new = (codec.parse(raw,config) for raw in (baseline_bytes,changed_bytes))
    need(tuple((u.key,u.speaker) for u in old.units) == tuple((u.key,u.speaker) for u in new.units))
    mapping = {left.key:right.source for left,right in zip(old.units,new.units,strict=True) if left.source!=right.source}
    need(codec.render(old,mapping,config) == changed_bytes)


def writer(module, image_module, original, target, output, original_info, target_info, checkpoint=None, progress=None):
    need(original_info == STOCK)
    check = checkpoint or (lambda:None)
    old_size,new_size = original_info['size'],target_info['size']
    delta = new_size-old_size
    need(abs(delta) < 2*1024**2 and delta%128==0)
    codec = module.BirthFlowchartDisplayArchive(check)
    old,new = (codec._index(source,size,digest).state for source,size,digest in
        ((original,old_size,STOCK['sha256']),(target,new_size,target_info['sha256'])))
    need(old.inherited is not None)
    qualify_text(codec.text,module.FORMAT_CONFIG,old.captions,new.captions)
    qualify_text(codec.codec.text,module.BODY_CONFIG,old.body,new.body)
    before, after = old.native.state.chunks, new.native.state.chunks
    need(tuple(row[0] for row in before[-3:]) == ('STRG','TXTR','AUDO'))
    need(before[:-3]==after[:-3] and before[-3][:3]==after[-3][:3])
    need(tuple((tag,header+delta,base+delta,stop+delta) for tag,header,base,stop in before[-2:])==after[-2:])
    _,_,base,tail = before[-3]
    need(after[-3][3]==tail+delta)
    prefix_slots = {4,base-4,*module.DISPLAY_SITES.values(),*(at for at,_ in module.REFERENCE_CELLS)}
    copies = exclude(0,base,0,((at,at+4) for at in prefix_slots))
    tail_slots = module._tail_offsets(original,old.native,delta)
    need(all(unpack('<I',exact(target,at+delta,4))[0]==word for at,word in tail_slots.items()))
    ignored = [(at,at+4) for at in tail_slots]
    need(len(old.native.members)==len(new.native.members)==70)
    for a,b in zip(old.native.members,new.native.members,strict=True):
        s,t = a.state,b.state
        need((a.key,a.name,s.size,s.width,s.height,s.start+delta,s.slot_end+delta)==
             (b.key,b.name,t.size,t.width,t.height,t.start,t.slot_end))
        if s.digest==t.digest:
            continue
        stock = exact(original,s.start,s.size)
        translated = exact(target,t.start,t.size)
        before_png = image_module.png_info(stock,check)[3]
        after_png = image_module.png_info(translated,check)[3]
        need(all(kind!=b'snPD' for kind,_,_ in before_png) and
             tuple(stock[a:b] for kind,a,b in before_png if kind not in (b'IDAT',b'snPD'))==
             tuple(translated[a:b] for kind,a,b in after_png if kind not in (b'IDAT',b'snPD')))
        image_module.FixedPrefixPNG(check=check).decode(translated,{'variant':image_module.VARIANT})
        ignored.append((s.start,s.start+s.size))
    copies.extend(exclude(tail,old_size,delta,ignored))
    result = encode(original,target,output,old_size,new_size,copies,check)
    need(result['original_sha256']==STOCK['sha256'] and result['output_sha256']==target_info['sha256'])
    if progress:
        progress(new_size)
    return result


def write(original, target, output, original_info, target_info, checkpoint=None, progress=None):
    from plugins.vn_gamemaker_txtr import birth_dual_title_codec, prefix_image
    from scriptneko.sdk import FormatError, GameAssetError

    try:
        return writer(birth_dual_title_codec, prefix_image, original, target, output,
                      original_info, target_info, checkpoint, progress)
    except (FormatError, GameAssetError) as error:
        raise PatchError('invalid_outputs') from error
