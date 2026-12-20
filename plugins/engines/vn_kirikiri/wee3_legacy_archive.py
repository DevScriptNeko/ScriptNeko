# SPDX-License-Identifier: GPL-3.0-only
"""Narrow plain-XP3 projection for the original WEE3 resource archive."""
from collections import Counter
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath
import unicodedata

from scriptneko.sdk import FormatError, GameAssetError

from .archive import CHAIN_VARIANT, XP3ArchiveCodec, _aliases, _fail, _size
from .wee3_legacy_scenario import CONFIG as SCENARIO_CONFIG, LegacyWee3Scenario
from .wee3_legacy_tips import CONFIG as TIPS_CONFIG, LegacyWee3Tips


VARIANT = 'wee3-legacy-unprotected-opaque-movie-v1'
LARGE_VIDEO_RECORD = '046f6173a975bb96947145229698df66187a1e8b02beec6c49deb58ed7f4d8c4'
INCOMPLETE_PNG = 'evimage/evcg51_02.png'
INCOMPLETE_PNG_RECORD = '6b2f7db120becb4a72aa0eaf505240c2509525a1077766b4e6c366cb10d93ae1'
MAX_SCRIPT_BYTES = 16 * 1024**2
MAX_SCRIPT_REPLACEMENTS = 128 * 1024**2


class LegacyWee3Xp3(XP3ArchiveCodec):
    codec_id = 'vn_kirikiri:wee3-legacy-xp3'
    projected_png_count = 1645

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            _fail('config', 'Select the exact plain WEE3 archive with its separately retained movie')

    @staticmethod
    def _projects_member(name):
        return name != INCOMPLETE_PNG and (
            PurePosixPath(name).suffix.lower() in ('.ks', '.png') or name == 'main/tipsdata.tjs')

    @staticmethod
    def _allows_large_opaque_member(name, raw):
        return PurePosixPath(name).suffix.lower() == '.mpg' and sha256(raw).hexdigest() == LARGE_VIDEO_RECORD

    def _native_metadata(self, source, *, variant):
        return super()._native_metadata(source, variant=CHAIN_VARIANT)

    def _valid_special_record(self, source, record):
        return record.name == INCOMPLETE_PNG and sha256(record.raw).hexdigest() == INCOMPLETE_PNG_RECORD

    def _parse(self, source, *, metadata_only=False, variant=VARIANT, native=None):
        snapshot = super()._parse(source, metadata_only=metadata_only, variant=variant, native=native)
        names = tuple(record.name for record in snapshot.records)
        sizes = Counter(PurePosixPath(member.name).suffix.lower() for member in snapshot.members)
        film = snapshot.records[2206] if len(names) == 2208 else None
        incomplete = snapshot.records[321] if film is not None else None
        if (film is None or not self._allows_large_opaque_member(film.name, film.raw)
                or not self._valid_special_record(source, incomplete)
                or film.original != 281_618_436 or len(snapshot.blocks) != 2 or snapshot.unknown
                or snapshot.unsafe_names or any(record.flags for record in snapshot.records)
                or len({unicodedata.normalize('NFC', name).casefold() for name in names}) != len(names)
                or sizes != {'.ks': 81, '.png': self.projected_png_count, '.tjs': 1}):
            _fail('variant', 'The native WEE3 locale and media directory are outside the verified scope')
        return snapshot

    def rebuild(self, source, index, replacements, output, config):
        """Accept only text changes that the original-based writers reproduce."""
        proof = self._checked(source, index, config)
        if not isinstance(replacements, Mapping):
            _fail('stream', 'WEE3 archive rebuilding requires a replacement mapping')
        captured = {}
        script_bytes = 0
        scenario, tips = LegacyWee3Scenario(), LegacyWee3Tips()
        for key in replacements:
            self._check()
            record = self._selected_record(proof, key)
            if key in captured or len(captured) >= len(index.members):
                _fail('limit', 'Too many or repeated WEE3 replacement streams')
            stream = replacements[key]
            if _aliases(stream, source) or _aliases(stream, output):
                _fail('stream', 'WEE3 replacement streams must be separate from the archive streams')
            if record.name == 'main/tipsdata.tjs':
                provider, settings = tips, TIPS_CONFIG
            elif PurePosixPath(record.name).suffix.lower() == '.ks':
                provider, settings = scenario, SCENARIO_CONFIG
            else:
                captured[key] = self._guard_other_replacement(source, record, stream)
                continue
            length = _size(stream)
            script_bytes += length
            if length > MAX_SCRIPT_BYTES or script_bytes > MAX_SCRIPT_REPLACEMENTS:
                _fail('limit', 'WEE3 native script replacements exceed the replay budget')
            accepted = b''.join(self._blocks(stream, 0, length))
            original = b''.join(self._member_blocks(source, record))
            self._verify_text(provider, settings, original, accepted, record.name)
            captured[key] = BytesIO(accepted)
        return super().rebuild(source, index, captured, output, config)

    def _guard_other_replacement(self, source, record, stream):
        return stream

    @staticmethod
    def _verify_text(provider, settings, original, accepted, member):
        try:
            before = provider.parse(original, settings)
            after = provider.parse(accepted, settings)
            if [(unit.key, unit.speaker, unit.gender) for unit in before.units] != [
                    (unit.key, unit.speaker, unit.gender) for unit in after.units]:
                _fail('document_identity', 'WEE3 replacement changed a script identity or speaker')
            updates = {old.key:new.source for old,new in zip(before.units, after.units)
                       if old.source != new.source}
            if provider.render(before, updates, settings) != accepted:
                _fail('document_integrity', 'WEE3 replacement changed bytes outside visible text spans')
        except FormatError as error:
            raise GameAssetError('document_integrity', 'WEE3 replacement does not match its native text schema', member) from error
