# SPDX-License-Identifier: GPL-3.0-only
"""Retain the complete menu archive and admit the exact title name map."""

from io import BytesIO

from plugins.vn_kirikiri.archive import XP3ArchiveCodec, _fail
from plugins.vn_wee3_menu.menu_archive import CONFIG, MenuArchive
from scriptneko.sdk import FormatError

from . import legacy_display_names as names


ARCHIVE='vn_wee3_original_display:legacy-visible-names-xp3'
PROFILE=('profile_wee3_original_display:windows-steam-527190-original-english-and-display-names','1.0.0')
MENU_CONFIG={'variant':'wee3-legacy-system-menus-v1',
             'shape_sha256':'0ba9d0aae5031a82796e014b4dca9e6b75e31701d2b455ebaf46e3360f90c2e4'}
NAME_CONFIG={'variant':names.VARIANT,'shape_sha256':'acf470c964ae89dfff42dca8d2f94f16189dabcafc38f9ffa56247753aa244a4'}


class VisibleNamesArchive(MenuArchive):
    codec_id=ARCHIVE

    def __init__(self):
        super().__init__(MENU_CONFIG)

    @staticmethod
    def _projects_member(name):
        return name==names.MEMBER or MenuArchive._projects_member(name)

    def _parse(self,source,*,metadata_only=False,variant=CONFIG['variant'],native=None):
        earlier=MenuArchive(MENU_CONFIG).inspect(source,CONFIG)
        projection=XP3ArchiveCodec._parse(self,source,metadata_only=metadata_only,variant=variant,native=native)
        previous=tuple(member for member in projection.members if member.name!=names.MEMBER)
        extra=tuple(member for member in projection.members if member.name==names.MEMBER)
        if previous!=earlier.members or projection.records!=earlier.state.records or len(extra)!=1:
            _fail('variant','The selected source differs from the original WEE3 menu archive')
        return projection

    def _guard_other_replacement(self,source,record,stream):
        if record.name!=names.MEMBER:
            return super()._guard_other_replacement(source,record,stream)
        original=b''.join(self._member_blocks(source,record))
        stream.seek(0)
        edited=stream.read(names.SIZE_LIMIT+1)
        codec=names.LegacyVisibleNames()
        try:
            before,after=(codec.parse(payload,NAME_CONFIG) for payload in (original,edited))
            changes={new.key:new.source for old,new in zip(before.units,after.units,strict=True) if old.source!=new.source}
            if codec.render(before,changes,NAME_CONFIG)!=edited:
                _fail('verification','WEE3 changes exceed the exact name display branches')
        except FormatError as error:
            _fail('verification',str(error))
        return BytesIO(edited)
