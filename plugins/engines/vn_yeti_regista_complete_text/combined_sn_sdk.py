# SPDX-License-Identifier: GPL-3.0-only
"""One stock Root Double SN archive with named dialogue and supplemental text."""
from collections import Counter
from collections.abc import Mapping

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit

from . import sn_compact, sn_repack_policy, sn_text, supplemental_sdk as extra
from .sdk_candidate import ArchiveSnapshot, read, size, write

OWNER = 'profile_root_double_complete_text'
ENGINE = 'vn_yeti_regista_complete_text'
PROFILE = f'{OWNER}:windows-steam-438130-en-scenario-with-extra-text'
ARCHIVE = f'{ENGINE}:root-double-combined-sn'
TEXT = f'{ENGINE}:root-double-combined-scene'
VERSION = '1.0.0'
SETTINGS = {'variant': 'root-double-1035581-combined-text-v1'}
DOCUMENTS = 520
DIALOGUE_COUNT = 64121
NAMED_COUNT = 36054


def config(value, error):
    if not isinstance(value, Mapping) or value != SETTINGS:
        raise error('config', 'Select exact Root Double complete English scenario for Steam build 1035581')


def key(field):
    return f'command-{field.command:08x}'


def scene_units(scene):
    dialogue, _ = sn_text.analysis(scene)
    yield from ((key(item), item.text, item.speaker) for item in dialogue)
    yield from ((item.key, item.text, None) for item in extra.fields(scene))


def patch(scene, translations):
    dialogue, _ = sn_text.analysis(scene)
    supplemental = extra.fields(scene)
    keys = {key(item) for item in dialogue} | {item.key for item in supplemental}
    sn_text.require(translations.keys() <= keys, 'Unknown combined Root Double text key')
    main = {item.command: translations[key(item)] for item in dialogue if key(item) in translations}
    additions = {item.key: translations[item.key] for item in supplemental if item.key in translations}
    # The supplemental scanner first sees the original dialogue pointers. Both
    # operations use window-aligned growth and only rewrite their own pointers.
    revised = extra.patch(scene, supplemental, additions) if additions else scene
    if main:
        revised = sn_compact.padded_scene(revised, dialogue, main)
    expected = [(unit, translations.get(unit, text), speaker) for unit, text, speaker in scene_units(scene)]
    sn_text.require(list(scene_units(revised)) == expected, 'Combined Root Double edits crossed text boundaries')
    return revised


class RootDoubleCombinedScene:
    api_version = 1
    format_id = TEXT
    version = VERSION

    def validate_config(self, value):
        config(value, FormatError)

    def parse(self, raw, value):
        self.validate_config(value)
        try:
            units = tuple(Unit(unit, text, speaker=speaker, order=order)
                          for order, (unit, text, speaker) in enumerate(scene_units(raw)))
        except ValueError as error:
            raise FormatError('scene', 'Invalid combined Root Double scenario') from error
        return Document(TEXT, raw, units, sn_text.digest(raw))

    def render(self, document, translations, value):
        self.validate_config(value)
        if type(document) is not Document or not isinstance(translations, Mapping):
            raise FormatError('snapshot', 'Expected the original scene and a translation mapping')
        fresh = self.parse(document.raw, value)
        if document != fresh or document.state != fresh.state:
            raise FormatError('snapshot', 'Combined Root Double scene changed after opening')
        try:
            return patch(document.raw, translations)
        except ValueError as error:
            raise FormatError('text', str(error)) from error


class RootDoubleCombinedArchive(extra.RootDoubleExtraArchive):
    codec_id = ARCHIVE
    version = VERSION

    def validate_config(self, value):
        config(value, GameAssetError)

    def inspect(self, source, value):
        self.validate_config(value)
        raw = self.read_stock(source)
        counts = Counter()
        named = 0
        members = []
        try:
            group = sn_text.scenes(sn_text.lzss.unpack(raw))
            for number, scene in enumerate(group[:-1]):
                self.cancellation.check()
                units = tuple(scene_units(scene))
                if units:
                    counts.update(unit.split('-', 1)[0] for unit, _, _ in units)
                    named += sum(bool(speaker) for _, _, speaker in units)
                    members.append(ArchiveMember(f'{number:03d}', f'scenario/{number:03d}.rds', len(scene)))
        except ValueError as error:
            raise GameAssetError('scene', 'Invalid combined Root Double scenario archive') from error
        if len(members) != DOCUMENTS or counts != extra.FIELD_COUNTS | {'command': DIALOGUE_COUNT} or named != NAMED_COUNT:
            raise GameAssetError('stock', 'Unexpected combined Root Double scenario layout')
        return ArchiveIndex(ARCHIVE, tuple(members), ArchiveSnapshot(group, sn_text.digest(raw)))

    def snapshot(self, source, index, value):
        self.validate_config(value)
        if type(index) is not ArchiveIndex or index.codec_id != ARCHIVE or type(index.state) is not ArchiveSnapshot:
            raise GameAssetError('snapshot', 'Expected indexed combined Root Double scenario archive')
        raw = self.read_stock(source)
        if sn_text.digest(raw) != index.state.packed_digest:
            raise GameAssetError('snapshot', 'Combined Root Double source changed after indexing')
        return raw, index.state.group

    def rebuild(self, source, index, replacements, output, value):
        raw, original = self.snapshot(source, index, value)
        if not isinstance(replacements, Mapping) or replacements.keys() - {member.key for member in index.members}:
            raise GameAssetError('member', 'Unknown combined Root Double replacement member')
        revised = list(original)
        try:
            for member, stream in replacements.items():
                self.cancellation.check()
                extent = size(stream)
                sn_text.require(0 < extent <= sn_text.MAX_MEMBER, 'Unsupported combined Root Double scene extent')
                target = read(stream, 0, extent)
                number = int(member)
                before = {unit: speaker for unit, _, speaker in scene_units(original[number])}
                after = tuple(scene_units(target))
                sn_text.require(before == {unit: speaker for unit, _, speaker in after},
                                'Root Double unit identities or speaker links changed')
                values = {unit: text for unit, text, _ in after}
                sn_text.require(patch(original[number], values) == target, 'Unexpected combined Root Double scene changes')
                revised[number] = target
            result = sn_repack_policy.build(raw, original, revised)[0] if revised != list(original) else raw
        except ValueError as error:
            raise GameAssetError('scene', 'Invalid combined Root Double rebuilt scene') from error
        write(output, result)
