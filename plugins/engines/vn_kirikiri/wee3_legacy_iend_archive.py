# SPDX-License-Identifier: GPL-3.0-only
"""Keep legacy v1 admission frozen and expose one separately qualified image."""
from collections.abc import Mapping
from dataclasses import replace
from io import BytesIO

from scriptneko.sdk import ArchiveMember

from .archive import _fail, _size
from .wee3_legacy_archive import INCOMPLETE_PNG, LegacyWee3Xp3
from .wee3_legacy_iend import LegacyWee3IendImage, MAX_BYTES, VARIANT as PNG_VARIANT
from .wee3_legacy_tips import LegacyWee3Tips
from . import wee3_menu, wee3_music, wee3_revision


VARIANT = 'wee3-legacy-unprotected-pinned-iend-v1'
CONFIG = {'variant':PNG_VARIANT}
ORIGINAL_ARCHIVE_SIZE = 1805628836


class LegacyWee3IendXp3(LegacyWee3Xp3):
    codec_id = 'vn_kirikiri:wee3-legacy-iend-xp3'
    projected_png_count = 1646

    @staticmethod
    def validate_config(config):
        variants = (VARIANT, wee3_menu.ARCHIVE, wee3_music.ARCHIVE, *wee3_revision.VARIANTS)
        if not isinstance(config, Mapping) or dict(config) not in tuple({'variant': v} for v in variants):
            _fail('config', 'Select the exact WEE3 archive with the qualified IEND variant')

    def _native_metadata(self, source, *, variant):
        # The legacy reader selects the standard chain parser for both layouts.
        # Keep their cached projection proofs distinct on a shared codec instance.
        *facts, key = super()._native_metadata(source, variant=variant)
        return (*facts, (variant, key))

    def inspect(self, source, config):
        index = super().inspect(source, config)
        if index.state.variant in wee3_revision.VARIANTS:
            wee3_revision.verify(self, source, index)
        return index

    def rebuild(self, source, index, replacements, output, config):
        config = self._configuration(config)
        if config["variant"] in wee3_revision.VARIANTS:
            return wee3_revision.rebuild(self, super().rebuild, source, index, replacements, output, config)
        return super().rebuild(source, index, replacements, output, config)

    def _visible(self, name, variant):
        return ((name == wee3_menu.MEMBER and variant in (wee3_menu.ARCHIVE, wee3_music.ARCHIVE, *wee3_revision.VARIANTS))
                or (name == wee3_music.MEMBER and variant in (wee3_music.ARCHIVE, wee3_revision.MUSIC))
                or super()._visible(name, variant))

    def _parse(self, source, *, metadata_only=False, variant=VARIANT, native=None):
        if variant not in (wee3_menu.ARCHIVE, wee3_music.ARCHIVE, *wee3_revision.VARIANTS):
            return super()._parse(source, metadata_only=metadata_only, variant=variant, native=native)
        # First establish the entire legacy projection with its original checks.
        state = super()._parse(source, metadata_only=metadata_only, variant=VARIANT, native=native)
        for field in ((wee3_menu, wee3_music) if variant in (wee3_music.ARCHIVE, wee3_revision.MUSIC) else (wee3_menu,)):
            extra = [record for record in state.records if record.name == field.MEMBER]
            if len(extra) != 1 or not 0 < extra[0].original <= field.LIMIT:
                _fail('variant', 'Expected the reviewed WEE3 text member')
        members = tuple(ArchiveMember(f'member-{n:06d}', r.name, r.original, r)
                        for n, r in enumerate(state.records) if self._visible(r.name, variant))
        return replace(state, variant=variant, members=members)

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
        if record.name in (wee3_menu.MEMBER, wee3_music.MEMBER):
            field = wee3_music if record.name == wee3_music.MEMBER else wee3_menu
            length = _size(stream)
            if not 0 < length <= field.LIMIT:
                _fail('limit', 'WEE3 text replacement exceeds its budget')
            original = b''.join(self._member_blocks(source, record))
            edited = b''.join(self._blocks(stream, 0, length))
            self._verify_text(LegacyWee3Tips(), field.CONFIG, original, edited, record.name)
            return BytesIO(edited)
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
        if isinstance(stream, wee3_revision._Span):
            # A local replay may have restored stock pixels with a new IDAT.
            wee3_revision.verified_png(codec, CONFIG, old, new)
            return BytesIO(edited)
        view=new.frames[0]
        canonical=codec.encode(old,{view.frame_id:view.png},CONFIG)
        if edited!=canonical:
            _fail('verification','WEE3 compatibility image is not a canonical pixel-only replacement')
        return BytesIO(edited)
