"""Exact Buried Stars speech and scenario source pair.

SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import dataclass
from io import BytesIO
from struct import pack, unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError, NativePackageContext

from .archive import _aliases, _size, _write
from .buried_speech import MAGIC, MAX_SIZE, validate_native_replacement
from .extended_bundle import PlainUnityFSArchiveCodec
from .freeze import configuration, mapping
from .letter_xml_archive import LetterXmlArchive
from .snapshot import same

VARIANT = 'buried-stars-2017-linked-speech-v1'
PREFIX = 'BuriedStars_Data/StreamingAssets/AssetBundles/Windows/'
STORY, SCENARIO = PREFIX + 'xls', PREFIX + 'contidata'


class SpeechArchive(LetterXmlArchive):
    variant = VARIANT
    unity_version = '2017.4.36f1'
    bundle_type = PlainUnityFSArchiveCodec
    max_archive = 64 * 1024**2


@dataclass(frozen=True)
class Snapshot:
    story: ArchiveIndex
    scenario: ArchiveIndex


def fail(code, message):
    raise GameAssetError(code, message)


class LinkedSpeechPair:
    api_version = 2
    version = '1.0.0'
    can_write = True

    def __init__(self, cancellation=None):
        self.archive = self.archive_class(cancellation)
        self.archive_config = {'variant': self.variant}

    def validate_config(self, config):
        try:
            value = configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Invalid linked speech configuration') from error
        if dict(value) != {'variant': self.variant}:
            fail('config', 'Select the exact linked speech package')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext:
            fail('context', 'Linked speech requires a native host context')

    def streams(self, sources):
        try:
            streams = mapping(sources, 2)
        except ValueError as error:
            raise GameAssetError('mapping', 'Invalid linked speech source mapping') from error
        if set(streams) != {self.story, self.scenario} or _aliases(streams[self.story], streams[self.scenario]):
            fail('sources', 'Select the independent native speech and scenario bundles')
        return streams

    def _inspect(self, streams):
        story, scenario = (self.archive.inspect(streams[name], self.archive_config)
                           for name in (self.story, self.scenario))
        if len(story.members) != 1 or len(scenario.members) != 1:
            fail('variant', 'Expected exactly one text asset per speech bundle')
        body, = story.members
        actor_source, = scenario.members
        size = len(self.magic) + 4 + body.size + actor_source.size
        if not 0 < body.size <= self.story_limit or not 0 < actor_source.size <= self.scenario_limit:
            fail('limit', 'Native linked speech exceeds the individual source budgets')
        return ArchiveIndex(self.codec_id, (ArchiveMember('speech', self.member_name, size),),
                            Snapshot(story, scenario))

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        return self._inspect(self.streams(sources))

    def checked(self, streams, index):
        fresh = self._inspect(streams)
        if type(index) is not ArchiveIndex or not same(index, fresh):
            fail('conflict', 'Native linked speech sources changed')
        return fresh.state

    def read_member(self, sources, index, key, output, config, *, context):
        self.validate_context(config, context=context)
        streams = self.streams(sources)
        state = self.checked(streams, index)
        index.member(key)
        if any(_aliases(stream, output) for stream in streams.values()):
            fail('stream', 'Linked speech member output must differ from its sources')
        _write(output, self.magic + pack('<I', state.story.members[0].size))
        for name, archive in ((self.story, state.story), (self.scenario, state.scenario)):
            self.archive.read_member(streams[name], archive, archive.members[0].key,
                                     output, self.archive_config)
        self.checked(streams, index)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        self.validate_context(config, context=context)
        streams = self.streams(sources)
        state = self.checked(streams, index)
        sinks = self.streams(outputs)
        try:
            changes = mapping(replacements, 1)
        except ValueError as error:
            raise GameAssetError('mapping', 'Invalid linked speech replacement mapping') from error
        if (any(_size(sink) or any(_aliases(sink, stream) for stream in streams.values())
                for sink in sinks.values())):
            fail('stream', 'Linked speech requires independent empty output streams')
        native = {}
        for key, stream in changes.items():
            index.member(key)
            if any(_aliases(stream, other) for other in (*streams.values(), *sinks.values())):
                fail('stream', 'Linked speech replacement requires an independent stream')
            size = _size(stream)
            if not len(self.magic) + 4 <= size <= self.story_limit + self.scenario_limit + len(self.magic) + 4:
                fail('limit', 'Linked speech replacement exceeds its byte budget')
            raw = self.archive.bundle._read(stream, 0, size)
            boundary = len(self.magic) + 4
            length, = unpack_from('<I', raw, len(self.magic))
            metadata = BytesIO()
            member = state.scenario.members[0]
            self.archive.read_member(streams[self.scenario], state.scenario, member.key,
                                     metadata, self.archive_config)
            if (not raw.startswith(self.magic) or not 0 < length <= self.story_limit
                    or raw[boundary + length:] != metadata.getvalue() or _size(stream) != size):
                fail('metadata', 'Linked speech replacement changed its native scenario source')
            story = state.story.members[0]
            original = BytesIO()
            self.archive.read_member(streams[self.story], state.story, story.key, original, self.archive_config)
            replacement = raw[boundary:boundary + length]
            try:
                self.validate_replacement(original.getvalue(), replacement)
            except FormatError as error:
                raise GameAssetError('metadata', 'Invalid linked speech replacement') from error
            native[story.key] = BytesIO(replacement)
        self.archive.rebuild(streams[self.story], state.story, native, sinks[self.story], self.archive_config)
        self.archive.rebuild(streams[self.scenario], state.scenario, {}, sinks[self.scenario], self.archive_config)
        self.checked(streams, index)


class BuriedSpeechPackage(LinkedSpeechPair):
    codec_id = 'vn_unity_container:buried-linked-speech'
    archive_class = SpeechArchive
    variant, magic = VARIANT, MAGIC
    story, scenario = STORY, SCENARIO
    member_name = 'speech.xls'
    story_limit, scenario_limit = MAX_SIZE + 32, 8 * 1024**2 + 32
    validate_replacement = staticmethod(validate_native_replacement)
