# SPDX-License-Identifier: GPL-3.0-only
"""Verify exact expanded To the Moon slots and emit stock-only ZIP deltas."""

from hashlib import sha256

from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import require
from scriptneko.sdk import FormatError, GameAssetError, RasterImageCodec


INPUT = 'lang.dat'
FAMILY = 'profile_moon_locales'
VERSION = '1.3.0'
IDENTITIES = {
    (f'{FAMILY}:windows-{locale.lower()}-slot-menus',VERSION):locale
    for locale in ('de','zh-CN','es','sk','ko','ru','pt-BR','pl','it','fr','tr')
}


def selected(profile, plan):
    slot=IDENTITIES.get((profile.get('profile_id'),profile.get('version')))
    if slot is None:
        return None
    from plugins.vn_moon_locale.compact_zip import SIZE, STOCK
    from plugins.vn_moon_locale.menu_zip import CODEC, VARIANT

    require(len(plan['files'])==1 and plan['files'][0].get('name')==plan['files'][0].get('path')==INPUT,
            'invalid_outputs')
    stock=plan['files'][0]
    require((stock.get('size'),stock.get('sha256'))==(SIZE,STOCK),'source_changed')
    sources=profile.get('sources',[])
    require(len(sources)==1 and sources[0].get('name')==INPUT and sources[0].get('sha256')==STOCK
            and sources[0].get('archive')=={'codec_id':CODEC,'version':'1.0.0','config':{'variant':VARIANT,'slot':slot}},
            'invalid_profile')
    return slot


def _dialogue(original, edited, slot, menu):
    from plugins.vn_moon_locale.reviewed import Menu, Story, UI, VARIANT

    codec=Menu() if menu else Story()
    config={'variant':UI} if menu else {'variant':VARIANT,'slot':slot}
    old=codec.parse(original,config)
    new=codec.parse(edited,config)
    require(len(old.units)==len(new.units),'invalid_outputs')
    updates={}
    for before,after in zip(old.units,new.units,strict=True):
        require((before.key,before.speaker)==(after.key,after.speaker),'invalid_outputs')
        if before.source!=after.source:
            updates[before.key]=after.source
    require(bool(updates) and codec.render(old,updates,config)==edited,'invalid_outputs')


def _image(name, original, edited):
    codec=RasterImageCodec('vn_moon_locale:stock-image-check')
    config={'format':'png' if name.endswith('.png') else 'jpeg'}
    old,new=(codec.decode(raw,config) for raw in (original,edited))
    require([(frame.frame_id,frame.width,frame.height) for frame in old.frames] ==
            [(frame.frame_id,frame.width,frame.height) for frame in new.frames],'invalid_outputs')


def extents(original, edited, slot, checkpoint):
    from plugins.vn_moon_locale import raw_zip
    from plugins.vn_moon_locale.menu_zip import admitted, dialogue_name
    from plugins.vn_moon_locale.zip_locale import archive, body

    before,_,_=raw_zip.layout(original)
    after,_,_=raw_zip.layout(edited)
    require([row.name for row in before]==[row.name for row in after],'invalid_outputs')
    updated={}
    with archive(original) as (stock,_),archive(edited) as (result,_):
        for a,b in zip(before,after,strict=True):
            checkpoint()
            if original[a.local_at:a.end]==edited[b.local_at:b.end]:
                continue
            require(admitted(slot,a.name),'invalid_outputs')
            old=body(stock,stock.getinfo(a.name))
            new=body(result,result.getinfo(a.name))
            require(old!=new,'invalid_outputs')
            if a.name in (dialogue_name(slot),f'lang/{slot}/meta.rxdata'):
                _dialogue(old,new,slot,a.name.endswith('/meta.rxdata'))
            else:
                _image(a.name,old,new)
            updated[a.name]=new
    require(updated and raw_zip.rebuild(original,updated)==edited,'invalid_outputs')
    return raw_zip.preserved_spans(original,edited)


def write(slot, item, original, revised, output, checkpoint):
    from plugins.vn_moon_locale.compact_zip import SIZE, STOCK
    from plugins.vn_moon_locale.menu_zip import SLOTS
    from plugins.vn_moon_locale.zip_locale import MAX_SOURCE, bounded_bytes

    require(slot in SLOTS and item['name']==item['path']==INPUT,'invalid_outputs')
    require(item['original']=={'size':SIZE,'sha256':STOCK},'source_changed')
    source=bounded_bytes(original,SIZE)
    require(len(source)==SIZE and sha256(source).hexdigest()==STOCK,'source_changed')
    expected=item['output']
    try:
        target=bounded_bytes(revised,MAX_SOURCE)
        require(len(target)==expected['size'] and sha256(target).hexdigest()==expected['sha256'],'output_changed')
        spans=extents(source,target,slot,checkpoint)
    except (FormatError,GameAssetError,ValueError) as error:
        raise PatchError('invalid_outputs') from error
    facts=encode(original,revised,output,len(source),len(target),spans,checkpoint)
    require(facts['original_sha256']==STOCK and facts['output_sha256']==expected['sha256']
            and facts['literal_bytes']==0,'invalid_outputs')
    return facts
