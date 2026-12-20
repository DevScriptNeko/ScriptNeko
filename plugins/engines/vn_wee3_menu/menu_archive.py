# SPDX-License-Identifier: GPL-3.0-only
"""Add the exact system menu to the frozen original WEE3 archive projection."""

from io import BytesIO

from plugins.vn_kirikiri.archive import XP3ArchiveCodec, _fail
from plugins.vn_kirikiri.wee3_legacy_iend_archive import LegacyWee3IendXp3, VARIANT as LEGACY

from . import menu_captions as labels


MENU = 'system/Menus.tjs'
CONFIG = {'variant':LEGACY}


class MenuArchive(LegacyWee3IendXp3):
    codec_id = 'vn_wee3_menu:legacy-system-menus-xp3'

    def __init__(self,caption_config):
        super().__init__()
        self.caption_config = caption_config

    @staticmethod
    def _projects_member(name):
        return name==MENU or LegacyWee3IendXp3._projects_member(name)

    def _parse(self,source,*,metadata_only=False,variant=LEGACY,native=None):
        prior = LegacyWee3IendXp3().inspect(source,CONFIG)
        complete = XP3ArchiveCodec._parse(self,source,metadata_only=metadata_only,variant=variant,native=native)
        comparison = tuple(member for member in complete.members if member.name!=MENU)
        added = tuple(member for member in complete.members if member.name==MENU)
        if comparison!=prior.members or complete.records!=prior.state.records or len(added)!=1:
            _fail('variant','The menu archive differs from the verified original edition')
        return complete

    def _guard_other_replacement(self,source,record,stream):
        if record.name!=MENU:
            return super()._guard_other_replacement(source,record,stream)
        stream.seek(0)
        target = stream.read(labels.SIZE_LIMIT+1)
        original = b''.join(self._member_blocks(source,record))
        codec = labels.LegacyMenusText()
        before,after = (codec.parse(raw,self.caption_config) for raw in (original,target))
        edits = {new.key:new.source for old,new in zip(before.units,after.units,strict=True) if old.source!=new.source}
        if codec.render(before,edits,self.caption_config)!=target:
            _fail('verification','The menu rewrite is outside the canonical visible caption spans')
        return BytesIO(target)
