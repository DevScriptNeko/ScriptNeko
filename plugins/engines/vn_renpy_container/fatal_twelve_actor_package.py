# SPDX-License-Identifier: GPL-3.0-only
"""Two-RPA package for local Fatal Twelve character metadata."""
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from itertools import groupby

from .archive import RPA3Python2ArchiveCodec, PY2_VARIANT, aliases, length
from .loader_package import capture
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Cancellation, FormatError, GameAssetError, NativePackageContext

from .fatal_twelve_actor_format import MAX_PROJECTED, prefix, split
from .fatal_twelve_actor_names import DECLARATION_PIN, MAX_METADATA


PACKAGE_ID = 'vn_renpy_container:fatal-twelve-authored-speakers-rpa'
CONFIG = {'variant': 'fatal-twelve-authored-speakers-rpa-v1'}
RPA = {'variant': PY2_VARIANT}
SYSTEM = 'game/system.rpa'
TRANSLATIONS = 'game/tl.rpa'
DECLARATION = 'characters.rpyc'


@dataclass(frozen=True, slots=True)
class Snapshot:
    system: ArchiveIndex
    translations: ArchiveIndex
    declaration: bytes


def fail(code, message):
    raise GameAssetError(code, message)


def packaged(name):
    return name.startswith('tl/english/scenario/') and name.endswith('.rpyc')


class FatalTwelveActorPackage:
    api_version = 2
    batch_read_api_version = 1
    codec_id = PACKAGE_ID
    version = '1.0.0'
    can_write = True
    selector = CONFIG
    scenario_archive = TRANSLATIONS

    def __init__(self, cancellation=None):
        self.cancellation = cancellation or Cancellation()
        self.native = RPA3Python2ArchiveCodec(self.cancellation)

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != self.selector:
            fail('config', 'Expected the exact Fatal Twelve actor package')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext:
            fail('context', 'An explicit native package context is required')

    @staticmethod
    def projected_member(group, name):
        return packaged(name)

    def inputs(self, sources, config, context):
        self.validate_context(config, context=context)
        streams = capture(sources, 2)
        if set(streams) != {SYSTEM, self.scenario_archive} or aliases(streams[SYSTEM], streams[self.scenario_archive]):
            fail('sources', 'Expected distinct Fatal Twelve system and locale archives')
        return streams

    def inspect(self, sources, config, *, context):
        streams = self.inputs(sources, config, context)
        system = self.native.inspect(streams[SYSTEM], RPA)
        locales = self.native.inspect(streams[self.scenario_archive], RPA)
        declaration = next((m for m in system.members if m.name == DECLARATION), None)
        if declaration is None or not 1 <= declaration.size <= MAX_METADATA:
            fail('sources', 'The expected Fatal Twelve declarations are missing')
        raw = BytesIO()
        self.native.read_member(streams[SYSTEM], system, declaration.key, raw, RPA)
        payload = raw.getvalue()
        if sha256(payload).hexdigest() != DECLARATION_PIN:
            fail('source_fingerprint', 'Fatal Twelve declarations differ from the original local source')
        header_size = len(prefix(payload))
        members = tuple(ArchiveMember(f'{group}:{m.key}', m.name, m.size + (header_size if self.projected_member(group, m.name) else 0))
                        for group, archive in (('s', system), ('t', locales)) for m in archive.members)
        return ArchiveIndex(self.codec_id, members, Snapshot(system, locales, payload))

    def checked(self, streams, index, context):
        if (type(index) is not ArchiveIndex or type(index.state) is not Snapshot
                or any(index._members_by_key.get(m.key) is not m for m in index.members)):
            fail('snapshot', 'Expected an original Fatal Twelve package index')
        # Re-read the bounded fingerprinted declarations and use native fresh
        # index checks in addition to comparing public member identities.
        fresh = self.inspect(streams, self.selector, context=context)
        if index != fresh or index.state.declaration != fresh.state.declaration:
            fail('snapshot', 'The local Fatal Twelve package changed')
        for file, native in ((SYSTEM, index.state.system), (self.scenario_archive, index.state.translations)):
            self.native.checked(streams[file], native, RPA)
        return fresh

    def read_member(self, sources, index, member_key, output, config, *, context):
        @contextmanager
        def single(_key):
            yield output

        self.read_members(sources, index, (member_key,), single, config, context=context)

    def read_members(self, sources, index, member_keys, open_output, config, *, context):
        streams = self.inputs(sources, config, context)
        fresh = self.checked(streams, index, context)
        if type(member_keys) is not tuple or len(member_keys) > len(fresh.members) or not callable(open_output):
            fail('contract', 'Fatal Twelve batch requires bounded exact keys and an output factory')
        if any(type(key) is not str for key in member_keys) or len(set(member_keys)) != len(member_keys):
            fail('contract', 'Fatal Twelve batch keys must be unique strings')
        members = tuple(fresh.member(key) for key in member_keys)
        metadata = prefix(fresh.state.declaration)
        for group, branch in groupby(members, key=lambda member: member.key[0]):
            file, native = (SYSTEM, fresh.state.system) if group == 's' else (self.scenario_archive, fresh.state.translations)
            selected = {member.key[2:]: member for member in branch}

            @contextmanager
            def guarded(key):
                member = selected[key]
                with open_output(member.key) as output:
                    if any(aliases(output, stream) for stream in streams.values()):
                        fail('stream', 'Fatal Twelve output aliases an input stream')
                    if self.projected_member(group, member.name):
                        self.native.output(streams[file], output)
                        self.native.write(output, metadata)
                        with BytesIO() as raw:
                            yield raw
                            raw.seek(0)
                            while block := raw.read(65536):
                                self.native.write(output, block)
                    else:
                        yield output

            self.native.read_members(streams[file], native, tuple(selected), guarded, RPA)
        self.checked(streams, index, context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        streams = self.inputs(sources, config, context)
        fresh = self.checked(streams, index, context)
        destinations = capture(outputs, 2)
        edits = capture(replacements, len(fresh.members))
        if set(destinations) != set(streams) or aliases(*destinations.values()):
            fail('stream', 'Expected two distinct Fatal Twelve output streams')
        if any(length(output) or output.tell() or any(aliases(output, inp) for inp in (*streams.values(), *edits.values()))
               for output in destinations.values()):
            fail('stream', 'Fatal Twelve outputs must be separate and empty')
        changes = {'s': {}, 't': {}}
        for member_key, stream in edits.items():
            self.cancellation.check()
            member = fresh.member(member_key)
            group, key = member_key.split(':', 1)
            if group == 's' and member.name == DECLARATION:
                fail('speaker_metadata', 'The Fatal Twelve character declarations are immutable')
            if self.projected_member(group, member.name):
                size = length(stream)
                if not 1 <= size <= MAX_PROJECTED:
                    fail('limit', 'The Fatal Twelve speaker projection exceeds its bounds')
                try:
                    metadata, raw = split(self.native.read(stream, 0, size))
                except FormatError as error:
                    raise GameAssetError('speaker_metadata', 'Invalid Fatal Twelve speaker projection') from error
                if metadata != fresh.state.declaration:
                    fail('speaker_metadata', 'The Fatal Twelve projection can only use the original local declaration')
                stream = BytesIO(raw)
            changes[group][key] = stream
        for group, name, native in (('s', SYSTEM, fresh.state.system), ('t', self.scenario_archive, fresh.state.translations)):
            if changes[group]:
                self.native.rebuild(streams[name], native, changes[group], destinations[name], RPA)
            else:
                self.native.copy(streams[name], 0, length(streams[name]), destinations[name])
        self.checked(streams, index, context)


class FatalTwelveJapaneseActorPackage(FatalTwelveActorPackage):
    codec_id = 'vn_renpy_container:fatal-twelve-japanese-authored-speakers-rpa'
    selector = {'variant': 'fatal-twelve-japanese-authored-speakers-rpa-v1'}
    scenario_archive = 'game/scenario.rpa'

    def validate_context(self, config, *, context):
        super().validate_context(config, context=context)
        if context.source_locale != 'ja':
            fail('context', 'Select Japanese for the exact Fatal Twelve base scenario')

    @staticmethod
    def projected_member(group, name):
        if group == 't':
            return name.startswith('scenario/') and name.endswith('.rpyc')
        return group == 's' and name in ('script.rpyc', 'screens.rpyc')
