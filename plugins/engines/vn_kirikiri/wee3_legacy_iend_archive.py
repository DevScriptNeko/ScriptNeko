# SPDX-License-Identifier: GPL-3.0-only
"""Keep legacy v1 admission frozen and expose one separately qualified image."""
from collections.abc import Mapping
from io import BytesIO

from .archive import _fail, _size
from .wee3_legacy_archive import INCOMPLETE_PNG, LegacyWee3Xp3
from .wee3_legacy_iend import LegacyWee3IendImage, MAX_BYTES, VARIANT as PNG_VARIANT


VARIANT = 'wee3-legacy-unprotected-pinned-iend-v1'
CONFIG = {'variant':PNG_VARIANT}
ORIGINAL_ARCHIVE_SIZE = 1805628836


class LegacyWee3IendXp3(LegacyWee3Xp3):
    codec_id = 'vn_kirikiri:wee3-legacy-iend-xp3'
    projected_png_count = 1646

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant':VARIANT}:
            _fail('config', 'Select the exact WEE3 archive with the qualified IEND variant')

    @staticmethod
    def _projects_member(name):
        return name == INCOMPLETE_PNG or LegacyWee3Xp3._projects_member(name)

    def _valid_special_record(self, source, record):
        if super()._valid_special_record(source,record):
            return True
        if (record.name != INCOMPLETE_PNG or not 33 <= record.original <= MAX_BYTES
                or len(record.segments)!=1):
            return False
        segment=record.segments[0]
        if segment.method!=0 or segment.offset<ORIGINAL_ARCHIVE_SIZE:
            return False
        body=b''.join(self._member_blocks(source,record))
        LegacyWee3IendImage().decode(body,CONFIG)
        return True

    def _guard_other_replacement(self, source, record, stream):
        if record.name != INCOMPLETE_PNG:
            return stream
        length=_size(stream)
        if not 33 <= length <= MAX_BYTES:
            _fail('limit', 'The exact WEE3 PNG replacement exceeds its budget')
        original=b''.join(self._member_blocks(source,record))
        edited=b''.join(self._blocks(stream,0,length))
        if edited==original:
            return BytesIO(edited)
        codec=LegacyWee3IendImage()
        old=codec.decode(original,CONFIG)
        new=codec.decode(edited,CONFIG)
        view=new.frames[0]
        canonical=codec.encode(old,{view.frame_id:view.png},CONFIG)
        if edited!=canonical:
            _fail('verification','WEE3 compatibility image is not a canonical pixel-only replacement')
        return BytesIO(edited)
