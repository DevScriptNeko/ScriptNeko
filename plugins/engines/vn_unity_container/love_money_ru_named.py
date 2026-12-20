# SPDX-License-Identifier: GPL-3.0-only
"""Pair native Russian story, narrator names and UI without touching CSV slots."""
from contextlib import contextmanager
from dataclasses import replace
from io import BytesIO
from itertools import groupby
from struct import pack

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, NativePackageContext

from .archive import _aliases, _size
from .freeze import mapping
from .love_money_named import checked_names, envelope, HEADER, NAMES, split, UI_FILE
from .love_money_package import LOCALIZATION, SCENARIO
from .love_money_ru_archive import LoveMoneyRussianArchive, VARIANT as SCENARIO_VARIANT
from .love_money_ru_script import encode_literals, parse as parse_story
from .love_money_ru_ui import LoveMoneyRussianUIArchive, VARIANT as UI_VARIANT
from .snapshot import same


FORMAT = 'vn_unity_container:love-money-ru-native-narrators'
PACKAGE = 'vn_unity_container:love-money-ru-named-story-ui'
VARIANT = 'love-money-ru-source-story-ui-v1'


class LoveMoneyRussianNamedText:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if dict(config) != {'variant': VARIANT}:
            raise FormatError('config', 'Select the exact Russian narrator projection')

    def parse(self, raw, config):
        self.validate_config(config)
        name_blob, payload = split(raw)
        names = checked_names(name_blob, locale='ru')
        base = parse_story(payload)
        try:
            units = tuple(replace(u, speaker=names[u.speaker]) if u.speaker else u for u in base.units)
        except KeyError as exc:
            raise FormatError('identity','Russian narrative source actor is absent from name table') from exc
        return Document(FORMAT, raw, units, (name_blob, base))

    def render(self, document, edits, config):
        fresh = self.parse(document.raw, config)
        if not same(fresh, document):
            raise FormatError('snapshot', 'Projected Russian narrator document changed')
        name_blob, base = fresh.state
        return envelope(name_blob, encode_literals(base, mapping(edits, len(base.units))))


class LoveMoneyRussianNamedPackage:
    api_version = 2
    batch_read_api_version = 1
    codec_id = PACKAGE
    version = '1.0.0'
    can_write = True
    story_cfg = {'variant': SCENARIO_VARIANT}
    ui_cfg = {'variant': UI_VARIANT}

    def __init__(self, cancellation=None):
        self.story = LoveMoneyRussianArchive(cancellation)
        self.ui = LoveMoneyRussianUIArchive(cancellation)

    @staticmethod
    def validate_context(config, *, context):
        if dict(config) != {'variant': VARIANT} or type(context) is not NativePackageContext or context.source_locale != 'ru':
            raise GameAssetError('context', 'Select the exact installed Russian source slot')

    @staticmethod
    def streams(sources):
        value = mapping(sources, 3)
        keys = (LOCALIZATION, SCENARIO, UI_FILE)
        if set(value) != set(keys) or any(_aliases(value[a], value[b])
                                           for i, a in enumerate(keys) for b in keys[i + 1:]):
            raise GameAssetError('sources', 'Expected independent installed story, localization and UI inputs')
        return value

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        sources = self.streams(sources)
        story = self.story.inspect(sources[SCENARIO], self.story_cfg)
        ui = self.ui.inspect(sources[UI_FILE], self.ui_cfg)
        name_record = next((m for m in ui.members if m.name == NAMES), None)
        if name_record is None:
            raise GameAssetError('sources', 'Russian narrator table is required')
        name_stream = BytesIO()
        self.ui.read_member(sources[UI_FILE], ui, name_record.key, name_stream, self.ui_cfg)
        names = name_stream.getvalue()
        checked_names(names, locale='ru')
        story_size = len(HEADER) + 4 + len(names)
        members = tuple(ArchiveMember('story-' + item.key, 'story/' + item.name,
                                      item.size + story_size, (SCENARIO, item.key)) for item in story.members)
        members += tuple(ArchiveMember('ui-' + item.key, 'ui/' + item.name, item.size, (UI_FILE, item.key))
                         for item in ui.members if item.name != NAMES)
        return ArchiveIndex(PACKAGE, members, (story, ui, names))

    def check(self, sources, index, config, context):
        fresh = self.inspect(sources, config, context=context)
        if not same(fresh, index):
            raise GameAssetError('snapshot', 'Russian source/narrator snapshot changed')
        return fresh

    def read_members(self, sources, index, keys, open_output, config, *, context):
        fresh = self.check(sources, index, config, context)
        story, ui, names = fresh.state
        if type(keys) is not tuple or len(set(keys)) != len(keys) or len(keys) > len(fresh.members):
            raise GameAssetError('contract', 'Expected bounded Russian native members')
        plan = (fresh.member(k).state for k in keys)
        for file, rows in groupby(plan, key=lambda cell: cell[0]):
            is_story = file == SCENARIO
            codec, base, cfg, prefix = (
                (self.story, story, self.story_cfg, 'story-') if is_story else
                (self.ui, ui, self.ui_cfg, 'ui-')
            )

            @contextmanager
            def wrapped(key):
                with open_output(prefix + key) as buffer:
                    if any(_aliases(buffer, stream) for stream in sources.values()):
                        raise GameAssetError('stream', 'Russian native output aliases an input')
                    if is_story:
                        header = HEADER + pack('<I', len(names)) + names
                        if buffer.write(header) != len(header):
                            raise GameAssetError('stream', 'Russian native output stopped early')
                    yield buffer

            codec.read_members(sources[file], base, tuple(k for _, k in rows), wrapped, cfg)

    def read_member(self, sources, index, key, output, config, *, context):
        @contextmanager
        def single(_):
            yield output

        self.read_members(sources, index, (key,), single, config, context=context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        fresh = self.check(sources, index, config, context)
        out = self.streams(outputs)
        if any(_size(sink) or any(_aliases(sink, source) for source in sources.values()) for sink in out.values()):
            raise GameAssetError('stream', 'Russian native archive sinks must be independent and empty')
        story, ui, names = fresh.state
        new_story, new_ui = {}, {}
        for key, stream in mapping(replacements, len(fresh.members)).items():
            if any(_aliases(stream, item) for item in (*sources.values(), *out.values())):
                raise GameAssetError('stream', 'Russian project replacement aliases another stream')
            file, native_key = fresh.member(key).state
            if file == SCENARIO:
                size = _size(stream)
                if not len(HEADER) < size <= 2 * 1024 ** 2:
                    raise GameAssetError('limit', 'Russian story replacement is outside its extent')
                supplied, native = split(self.story.bundle._read(stream, 0, size))
                if supplied != names:
                    raise GameAssetError('metadata', 'Russian story replacement changed the immutable narrator table')
                new_story[native_key] = BytesIO(native)
            else:
                new_ui[native_key] = stream
        self.story.rebuild(sources[SCENARIO], story, new_story, out[SCENARIO], self.story_cfg)
        self.ui.rebuild(sources[UI_FILE], ui, new_ui, out[UI_FILE], self.ui_cfg)
        original = sources[LOCALIZATION]
        original.seek(0)
        remaining = _size(original)
        while remaining:
            raw = original.read(min(65536, remaining))
            if type(raw) is not bytes or not raw or out[LOCALIZATION].write(raw) != len(raw):
                raise GameAssetError('stream', 'Failed to preserve the separate localization bundle')
            remaining -= len(raw)
