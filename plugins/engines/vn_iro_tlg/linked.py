# SPDX-License-Identifier: GPL-3.0-only
"""Retain the explicit actor across one verified display helper."""
from dataclasses import replace
from plugins.vn_iroseka_native.plugin import Messages, NAMES, local_name, need, U32


class LinkedMessages(Messages):
    format_id = 'vn_iro_tlg:messages'

    def parse(self,raw,config):
        doc = super().parse(raw,config)
        # Exact source offsets remain valid after HCB push relocation. The
        # parent authenticates the complete immutable instruction skeleton.
        anchor = 1686334
        need(raw[anchor-19:anchor] == b'\x02'+U32.pack(736)+bytes([8])*9+b'\x02'+U32.pack(115326))
        need(raw[736:744] == bytes.fromhex('01 03 00 0c 03 15 df 00'))
        pos = next((i for i,(start,_) in enumerate(doc.state) if start==anchor),None)
        need(pos is not None and doc.units[pos].key=='message-1686334' and not doc.units[pos].speaker)
        units = list(doc.units)
        units[pos] = replace(units[pos],speaker=local_name(raw,NAMES[736]))
        return replace(doc,format_id=self.format_id,units=tuple(units))
