# SPDX-License-Identifier: GPL-3.0-only
"""DR1, Steam 1312478. Join debate cues by the entire command block."""
from dataclasses import replace
from hashlib import sha256
import struct
from . import matched, texts
from .debate_index import DEBATE
from plugins.vn_agar import dr_tables, dr_menu_icons

LIN = {'variant':'dr1-1312478-lin-debates-v4'}
SAVE = {'variant':'dr1-1312478-save-labels','table':'sv'}
MENU = {'variant':'dr1-1312478-menu'}
ICNS = {'variant':'dr1-1312478-legacy-icons'}


class Lin(texts.Lin):
    format_id = 'vn_agar_dr1:lin-debates'
    settings = LIN

    def parse(self,raw,config):
        self.validate_config(config)
        doc = matched.Lin().parse(raw,matched.LIN)
        limit = struct.unpack_from('<I',raw,8)[0]
        links = dict(DEBATE.get(sha256(raw[:limit]).hexdigest(),()))
        units = []
        for u in doc.units:
            actor = links.get(int(u.key[-6:]))
            if actor is not None:
                name = texts.NAMES[texts.SLOTS[actor]]
                texts.require(u.speaker in (None,name))
                u = replace(u,speaker=name)
            units.append(u)
        return texts.Document(self.format_id,raw,tuple(units),doc.state)


class SaveLabels(dr_tables.BinText):
    format_id = 'vn_agar_dr1:save-labels'
    variant = SAVE['variant']
    sizes = {'sv':(16224,(71,65,65,44,44,8))}


class Menu(dr_menu_icons.Menu):
    format_id = 'vn_agar_dr1:menu'
    settings = MENU


class Family(dr_menu_icons.Icons):
    codec_id = 'vn_agar_dr1:family'
    settings = ICNS
