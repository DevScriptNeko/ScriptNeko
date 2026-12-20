# SPDX-License-Identifier: GPL-3.0-only
"""Validate the compact LWG write canonically before stock-relative XFL transport."""

from scriptneko.game_patches import gahkthun_static_xfl_stock as stock

from plugins.vn_liar_plain.compact_codecs import GahkthunCompactLwg
from plugins.vn_liar_plain import lwg


GRAPHIC='vn_liar_plain:gahkthun-compact-lwg'


def verify_edit(rule,before,after):
    if rule['codec_id']!=GRAPHIC:
        return stock.verify_edit(rule,before,after)
    codec=GahkthunCompactLwg()
    config=rule['config']
    old,new=(codec.decode(raw,config) for raw in (before,after))
    stock.require([(frame.frame_id,frame.width,frame.height) for frame in old.frames]==
                  [(frame.frame_id,frame.width,frame.height) for frame in new.frames])
    changed={target.frame_id:target.png for source,target in zip(old.frames,new.frames,strict=True) if source.png!=target.png}
    stock.require(bool(changed) and codec.encode(old,changed,config)==after)


PROFILE = ('profile_gahkthun_localization:windows-steam-458380-cumulative-english-static-compact', '1.9.0')
require = stock.require
selected_rule = stock.selected_rule


def validate_plan(profile, plan, extras):
    if profile.get('profile_id') != PROFILE[0]:
        return None
    require(profile.get('version') == PROFILE[1], 'invalid_profile')
    existing = dict(zip(('profile_id', 'version'), stock.PSD_PROFILE))
    scope = stock.validate_plan(existing, plan, extras)
    return {
        name: row | {'rules': [
            dict(rule, codec=rule['codec'] | {'codec_id': GRAPHIC}) if rule['codec']['codec_id'] == lwg.ID else rule
            for rule in row['rules']]}
        for name, row in scope.items()
    }
