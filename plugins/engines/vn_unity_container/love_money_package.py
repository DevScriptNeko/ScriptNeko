"""Native scenario and English localization bundles for Love, Money, Rock'n'Roll.

SPDX-License-Identifier: GPL-3.0-only
"""
from contextlib import contextmanager
from dataclasses import dataclass
from io import BytesIO
import re
from struct import unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError, NativePackageContext

from .archive import _aliases, _size
from .freeze import configuration, mapping
from .letter_xml_archive import CabSidecarArchive
from .love_money_text import MAGIC, OBJECT_LIMIT, project, unpack, validate_replacement
from .love_money_textures import STRIPPED, StrippedUnity6Bundle
from .opus_actor_links import wire_string
from .snapshot import same

VARIANT = 'love-money-unity6-en-scenario-pair-v1'
ROOT = "Love, Money, Rock'n'Roll_Data/StreamingAssets/aa/StandaloneWindows64/"
LOCALIZATION = ROOT + '46461dd536697acd3c4520cbd92c692e.bundle'
SCENARIO = ROOT + '1b413943a8ee1bb2c2165c3a3e9d3cfa.bundle'
LOCALE_PATH = 'Assets/text/translations/game/scenario/en/'
SCENARIO_PATH = 'Assets/text/scenario/'
COUNT = 77


def fail(code, message):
    raise GameAssetError(code, message)


@dataclass(frozen=True)
class Snapshot:
    localization: ArchiveIndex
    scenario: ArchiveIndex


@dataclass(frozen=True)
class Entry:
    localized_key: str
    scenario_key: str


class TextArchive(CabSidecarArchive):
    variant = VARIANT
    unity_version = STRIPPED
    bundle_type = StrippedUnity6Bundle


def asset_paths(archive, opened):
    public, native, _, _ = opened
    inner = public.state.inner_index
    records = tuple(member for member in inner.members if member.state.class_id == 142)
    if len(records) != 1 or not 12 <= records[0].size <= 256 * 1024:
        fail('variant', 'Expected exactly one bounded native AssetBundle index')
    entry = records[0]
    data = archive.inner.read(native, inner.state.data_offset + entry.state.relative_offset, entry.size)
    _, position = wire_string(data, 0, 512)
    if position + 4 > len(data):
        fail('bounds', 'Truncated native AssetBundle preload count')
    count, = unpack_from('<I', data, position)
    position += 4 + 12 * count
    if count > 2048 or position + 4 > len(data):
        fail('bounds', 'Native AssetBundle preload table exceeds its bounds')
    count_paths, = unpack_from('<I', data, position)
    position += 4
    if not 1 <= count_paths <= 2048:
        fail('limit', 'Native AssetBundle container index exceeds its bounds')
    selected = {inner.member(member.key).state.path_id: member for member in public.members}
    paths = {}
    for _ in range(count_paths):
        path, position = wire_string(data, position, 1024)
        if position + 20 > len(data):
            fail('bounds', 'Truncated native AssetBundle container entry')
        start, length, file_id, path_id = unpack_from('<iiiq', data, position)
        position += 20
        if not 0 <= start <= count or not 0 <= length <= count - start or path in paths:
            fail('metadata', 'Invalid native AssetBundle container entry')
        if file_id == 0 and path_id in selected:
            paths[path] = selected[path_id]
    return paths


class LoveMoneyPackage:
    api_version = 2
    codec_id = 'vn_unity_container:love-money-linked-en'
    version = '1.0.0'
    batch_read_api_version = 1
    can_write = True
    locale_path = LOCALE_PATH
    opaque_unpaired = frozenset()

    def __init__(self, cancellation=None):
        self.archive = TextArchive(cancellation)
        self.config = {'variant': VARIANT}

    @staticmethod
    def validate_config(config):
        try:
            value = configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Invalid Love, Money, Rock’n’Roll package configuration') from error
        if dict(value) != {'variant': VARIANT}:
            fail('config', 'Select the exact English native scenario pair')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale != 'en':
            fail('context', 'The native scenario pair selects the English source slot')

    @staticmethod
    def streams(value):
        try:
            streams = mapping(value, 2)
        except ValueError as error:
            raise GameAssetError('mapping', 'Invalid native localization source mapping') from error
        if set(streams) != {LOCALIZATION, SCENARIO} or _aliases(streams[LOCALIZATION], streams[SCENARIO]):
            fail('sources', 'Select the independent English localization and scenario bundles')
        return streams

    def opened(self, streams):
        return tuple(self.archive._open(self.archive._capture(streams[path]))
                     for path in (LOCALIZATION, SCENARIO))

    def index(self, opened):
        localized, scenarios = (asset_paths(self.archive, item) for item in opened)
        members = []
        for path, member in sorted(localized.items()):
            if not path.startswith(self.locale_path):
                continue
            relative = path.removeprefix(self.locale_path)
            if relative in self.opaque_unpaired:
                continue
            if not re.fullmatch(r'(?:[a-z_]+/)?day[0-9]{1,2}\.csv', relative):
                fail('variant', 'Unexpected native English scenario path')
            script = scenarios.get(SCENARIO_PATH + relative.removesuffix('.csv') + '.txt')
            if script is None or not all(8 <= obj.size <= OBJECT_LIMIT for obj in (member, script)):
                fail('sources', 'A native English localization pair is missing or oversized')
            members.append(ArchiveMember(member.key, relative, len(MAGIC) + 4 + member.size + script.size,
                                         Entry(member.key, script.key)))
        if len(members) != COUNT:
            fail('variant', 'Unexpected native English scenario pair count')
        return ArchiveIndex(self.codec_id, tuple(members), Snapshot(opened[0][0], opened[1][0]))

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        return self.index(self.opened(self.streams(sources)))

    def checked(self, streams, index):
        opened = self.opened(streams)
        fresh = self.index(opened)
        if (type(index) is not ArchiveIndex or not same(index, fresh)
                or any(index._members_by_key.get(member.key) is not member for member in index.members)):
            fail('conflict', 'Native localization sources changed')
        return fresh, opened

    def text(self, opened, key):
        public, native, _, _ = opened
        inner = public.state.inner_index
        member = inner.member(key)
        return self.archive.inner.read(native, inner.state.data_offset + member.state.relative_offset, member.size)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        self.validate_context(config, context=context)
        streams = self.streams(sources)
        fresh, opened = self.checked(streams, index)
        if type(keys) is not tuple or len(keys) > COUNT or len(set(keys)) != len(keys) or not callable(open_output):
            fail('contract', 'Native localization batch requires unique bounded keys')
        for key in keys:
            entry = fresh.member(key).state
            body = project(self.text(opened[0], entry.localized_key), self.text(opened[1], entry.scenario_key))
            with open_output(key) as output:
                if any(_aliases(output, stream) for stream in streams.values()):
                    fail('stream', 'Native localization output must differ from the inputs')
                self.archive.bundle._emit(output, body)
        self.checked(streams, index)

    def read_member(self, sources, index, key, output, config, *, context):
        @contextmanager
        def single(_):
            yield output
        self.read_members(sources, index, (key,), single, config, context=context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        self.validate_context(config, context=context)
        streams, sinks = self.streams(sources), self.streams(outputs)
        fresh, opened = self.checked(streams, index)
        try:
            changes = mapping(replacements, COUNT)
        except ValueError as error:
            raise GameAssetError('mapping', 'Invalid native localization replacements') from error
        if any(_size(sink) or any(_aliases(sink, stream) for stream in streams.values()) for sink in sinks.values()):
            fail('stream', 'Native localization rebuild requires independent empty outputs')
        native = {}
        for key, stream in changes.items():
            entry = fresh.member(key).state
            if any(_aliases(stream, other) for other in (*streams.values(), *sinks.values())):
                fail('stream', 'Native localization replacement aliases an input or output')
            size = _size(stream)
            if not 16 <= size <= 2 * OBJECT_LIMIT + len(MAGIC) + 4:
                fail('limit', 'Native localization replacement exceeds its byte budget')
            raw = self.archive.bundle._read(stream, 0, size)
            try:
                localized, scenario = unpack(raw)
                original_scenario = self.text(opened[1], entry.scenario_key)
                if scenario != original_scenario:
                    fail('metadata', 'Native localization replacement changed the read-only scenario')
                original = self.text(opened[0], entry.localized_key)
                validate_replacement(original, localized, original_scenario)
            except FormatError as error:
                raise GameAssetError('metadata', 'Invalid native localization replacement') from error
            native[entry.localized_key] = BytesIO(localized)
        self.archive.rebuild(streams[LOCALIZATION], opened[0][0], native, sinks[LOCALIZATION], self.config)
        self.archive.rebuild(streams[SCENARIO], opened[1][0], {}, sinks[SCENARIO], self.config)
        self.checked(streams, index)
