# SPDX-License-Identifier: GPL-3.0-only
"""Native Russian story source transport for the installed Love, Money bundle."""
from io import BytesIO
import re

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError

from .archive import _aliases, _size
from .freeze import mapping
from .love_money_package import COUNT, SCENARIO_PATH, TextArchive, asset_paths
from .love_money_ru_script import VARIANT, canonical


ARCHIVE = 'vn_unity_container:love-money-ru-scenario-literals'
SELECTED = re.compile(r'(?:[a-z_]+/)?day[0-9]{1,2}\.txt')


class LoveMoneyRussianArchive(TextArchive):
    codec_id = ARCHIVE
    variant = VARIANT
    max_archive = 16 * 1024 ** 2

    def _open(self, original):
        public, native, source, outer = super()._open(original)
        paths = asset_paths(self, (public, native, source, outer))
        names = {obj.key: path.removeprefix(SCENARIO_PATH) for path, obj in paths.items()
                 if path.startswith(SCENARIO_PATH) and SELECTED.fullmatch(path.removeprefix(SCENARIO_PATH))}
        if len(names) != COUNT:
            raise GameAssetError('variant', 'Expected all 77 installed Russian scenes')
        members = tuple(ArchiveMember(member.key, names[member.key], member.size)
                        for member in public.members if member.key in names)
        return ArchiveIndex(self.codec_id, members, public.state), native, source, outer

    def rebuild(self, source, index, replacements, output, config):
        self.validate_config(config)
        public, raw, _, _ = self._checked(self._capture(source), index)
        safe = {}
        for key, stream in mapping(replacements, COUNT).items():
            public.member(key)
            if _aliases(stream, source) or _aliases(stream, output):
                raise GameAssetError('stream', 'Russian scenario replacement aliases a source')
            size = _size(stream)
            if not 8 <= size <= 2 * 1024 ** 2:
                raise GameAssetError('limit', 'Russian scenario replacement exceeds its byte budget')
            native = public.state.inner_index
            member = native.member(key)
            old = self.inner.read(raw, native.state.data_offset + member.state.relative_offset, member.size)
            new = self.bundle._read(stream, 0, size)
            try:
                canonical(old, new)
            except FormatError as exc:
                raise GameAssetError('metadata', 'Russian scenario changed opaque control data', key) from exc
            safe[key] = BytesIO(new)
        super().rebuild(source, index, safe, output, config)
