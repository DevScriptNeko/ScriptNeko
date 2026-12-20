# SPDX-License-Identifier: GPL-3.0-only
"""Guarded native Unity transport for the dedicated Love, Money UI bundle."""
from io import BytesIO

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError

from .archive import _aliases, _size
from .freeze import mapping
from .love_money_package import TextArchive, asset_paths
from .love_money_ui_text import VARIANT, verify_replacement


ID = 'vn_unity_container:love-money-ui-archive'
PREFIX = 'Assets/text/translations/'
COUNT = 25
LIMIT = 1024 ** 2


class LoveMoneyUIArchive(TextArchive):
    codec_id = ID
    variant = VARIANT
    replacement_guard = staticmethod(verify_replacement)
    max_archive = 4 * 1024 ** 2

    def _open(self, original):
        public, native, source, outer = super()._open(original)
        paths = asset_paths(self, (public, native, source, outer))
        if (len(paths) != COUNT or len(public.members) != COUNT
                or any(not path.startswith(PREFIX) or not path.endswith('.xml') for path in paths)
                or len({asset.key for asset in paths.values()}) != COUNT):
            raise GameAssetError('variant', 'Expected all 25 native UI translation XML assets')
        named = {asset.key: path.removeprefix(PREFIX) for path, asset in paths.items()}
        result = ArchiveIndex(ID, tuple(ArchiveMember(asset.key, named[asset.key], asset.size)
                                        for asset in public.members), public.state)
        return result, native, source, outer

    def rebuild(self, source, index, replacements, output, config):
        self.validate_config(config)
        archive, native, _, _ = self._checked(self._capture(source), index)
        inner = archive.state.inner_index
        safe = {}
        for key, stream in mapping(replacements, COUNT).items():
            archive.member(key)
            member = inner.member(key)
            size = _size(stream)
            if _aliases(stream, source) or _aliases(stream, output) or not 8 <= size <= LIMIT:
                raise GameAssetError('stream', 'Invalid native UI replacement stream')
            start = inner.state.data_offset + member.state.relative_offset
            old = self.inner.read(native, start, member.size)
            new = self.bundle._read(stream, 0, size)
            try:
                self.replacement_guard(old, new)
            except FormatError as exc:
                raise GameAssetError('metadata', 'Invalid English native UI replacement') from exc
            safe[key] = BytesIO(new)
        super().rebuild(source, index, safe, output, config)
