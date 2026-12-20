# SPDX-License-Identifier: GPL-3.0-only
"""Three-RPA package for local fault character metadata."""
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from itertools import combinations, groupby

from .archive import RPA3Python2ArchiveCodec, PY2_VARIANT, aliases, length
from .loader_package import capture
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Cancellation, FormatError, GameAssetError, NativePackageContext

from .fatal_twelve_actor_format import MAX_PROJECTED, prefix, split
from .fault_one_actor_metadata import PIN as DECLARATION_PIN, DECLARATION_SIZE as MAX_METADATA


PACKAGE_ID = 'vn_renpy_container:fault-one-local-character-package'
CONFIG = {'variant': 'fault-one-local-character-package-v1'}
RPA = {'variant': PY2_VARIANT}
FILES = {'s': 'game/archive.rpa', 't': 'game/archive2.rpa', 'i': 'game/9i.rpa'}
DECLARATION = 'actors.rpyc'
PROJECTED = ('9i/interface/encyclopedia/encyclopedia.rpyc', '9i/interface/investigation/ritorin.rpyc', '9i/interface/mainmenu/mainmenu.rpyc', '9i/interface/quickmenu/quickmenu.rpyc', '9i/interface/saveload/saveload.rpyc', '9i/interface/settings/settings.rpyc', 'chapter1.rpyc', 'chapter2.rpyc', 'chapter3.rpyc', 'chapter4.rpyc', 'chapter5.rpyc', 'chapter6.rpyc', 'chapter7.rpyc', 'chapter8.rpyc', 'interface/democard/democard.rpyc', 'interface/gallery/gallery.rpyc', 'interface/gallery/musicroom.rpyc', 'savecompat.rpyc')


@dataclass(frozen=True, slots=True)
class Snapshot:
    archives: tuple[tuple[str, ArchiveIndex], ...]
    declaration: bytes


def fail(code, message):
    raise GameAssetError(code, message)


def packaged(name):
    return name in PROJECTED


class FaultOneActorPackage:
    api_version = 2
    batch_read_api_version = 1
    codec_id = PACKAGE_ID
    version = '1.0.0'
    can_write = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation or Cancellation()
        self.native = RPA3Python2ArchiveCodec(self.cancellation)

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Expected the exact fault actor package')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext:
            fail('context', 'An explicit native package context is required')

    def inputs(self, sources, config, context):
        self.validate_context(config, context=context)
        streams = capture(sources, len(FILES))
        if set(streams) != set(FILES.values()) or any(aliases(streams[a],streams[b]) for a,b in combinations(streams,2)):
            fail('sources', 'Expected distinct fault system and locale archives')
        return streams

    def inspect(self, sources, config, *, context):
        streams = self.inputs(sources, config, context)
        archives = tuple((group,self.native.inspect(streams[file],RPA)) for group,file in FILES.items())
        system = dict(archives)['s']
        declaration = next((m for m in system.members if m.name == DECLARATION), None)
        if declaration is None or not 1 <= declaration.size <= MAX_METADATA:
            fail('sources', 'The expected fault declarations are missing')
        raw = BytesIO()
        self.native.read_member(streams[FILES['s']], system, declaration.key, raw, RPA)
        payload = raw.getvalue()
        if sha256(payload).hexdigest() != DECLARATION_PIN:
            fail('source_fingerprint', 'fault declarations differ from the original local source')
        header_size = len(prefix(payload))
        members = tuple(ArchiveMember(f'{group}:{m.key}', m.name, m.size + (header_size if packaged(m.name) else 0))
                        for group, archive in archives for m in archive.members)
        return ArchiveIndex(self.codec_id, members, Snapshot(archives, payload))

    def checked(self, streams, index, context):
        if (type(index) is not ArchiveIndex or type(index.state) is not Snapshot
                or any(index._members_by_key.get(m.key) is not m for m in index.members)):
            fail('snapshot', 'Expected an original fault package index')
        # Re-read the bounded fingerprinted declarations and use native fresh
        # index checks in addition to comparing public member identities.
        fresh = self.inspect(streams, CONFIG, context=context)
        if index != fresh or index.state.declaration != fresh.state.declaration:
            fail('snapshot', 'The local fault package changed')
        for group, native in index.state.archives:
            self.native.checked(streams[FILES[group]], native, RPA)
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
            fail('contract', 'fault batch requires bounded exact keys and an output factory')
        if any(type(key) is not str for key in member_keys) or len(set(member_keys)) != len(member_keys):
            fail('contract', 'fault batch keys must be unique strings')
        members = tuple(fresh.member(key) for key in member_keys)
        metadata = prefix(fresh.state.declaration)
        for group, branch in groupby(members, key=lambda member: member.key[0]):
            file, native = FILES[group], dict(fresh.state.archives)[group]
            selected = {member.key[2:]: member for member in branch}

            @contextmanager
            def guarded(key):
                member = selected[key]
                with open_output(member.key) as output:
                    if any(aliases(output, stream) for stream in streams.values()):
                        fail('stream', 'fault output aliases an input stream')
                    if packaged(member.name):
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
        destinations = capture(outputs, len(FILES))
        edits = capture(replacements, len(fresh.members))
        if set(destinations) != set(streams) or any(aliases(a,b) for a,b in combinations(destinations.values(),2)):
            fail('stream', 'Expected three distinct fault output streams')
        if any(length(output) or output.tell() or any(aliases(output, inp) for inp in (*streams.values(), *edits.values()))
               for output in destinations.values()):
            fail('stream', 'fault outputs must be separate and empty')
        changes = {group:{} for group in FILES}
        for member_key, stream in edits.items():
            self.cancellation.check()
            member = fresh.member(member_key)
            group, key = member_key.split(':', 1)
            if group == 's' and member.name == DECLARATION:
                fail('speaker_metadata', 'The fault character declarations are immutable')
            if packaged(member.name):
                size = length(stream)
                if not 1 <= size <= MAX_PROJECTED:
                    fail('limit', 'The fault speaker projection exceeds its bounds')
                try:
                    metadata, raw = split(self.native.read(stream, 0, size))
                except FormatError as error:
                    raise GameAssetError('speaker_metadata', 'Invalid fault speaker projection') from error
                if metadata != fresh.state.declaration:
                    fail('speaker_metadata', 'The fault projection can only use the original local declaration')
                stream = BytesIO(raw)
            changes[group][key] = stream
        for group, native in fresh.state.archives:
            name = FILES[group]
            if changes[group]:
                self.native.rebuild(streams[name], native, changes[group], destinations[name], RPA)
            else:
                self.native.copy(streams[name], 0, length(streams[name]), destinations[name])
        self.checked(streams, index, context)
