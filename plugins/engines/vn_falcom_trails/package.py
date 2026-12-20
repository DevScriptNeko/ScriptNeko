# SPDX-License-Identifier: GPL-3.0-only
"""Private paired FPAC package for the witnessed English source edition."""

from collections.abc import Mapping
from contextlib import nullcontext
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath
from struct import error as StructError

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError, NativePackageContext
from . import wire_fpac as fpac, plain_fpac_rebuild

from . import codec, story_wire, table_wire, ui_wire


SCRIPT = 'pac/steam/script_en.pac'
TABLES = 'pac/steam/table_en.pac'
NAMES_MEMBER = 'table_en/t_name.tbl'
ACTIVE_MEMBER = 'table_en/t_active_voice.tbl'
VARIANT = 'trails-sky-en-native-text-v1'
LIMIT_REPLACEMENTS = 128 * 1024**2


@dataclass(frozen=True)
class View:
    archive: str
    offset: int
    length: int
    prefix: bytes
    config: tuple


@dataclass(frozen=True)
class Snapshot:
    sources: tuple
    language: NativePackageContext


def read_exact(source, at, length):
    source.seek(at)
    value = source.read(length)
    if len(value) != length:
        raise GameAssetError('stream', 'Trails data ended inside a native FPAC extent')
    return value


def source_digest(source):
    extent = source.seek(0, 2)
    source.seek(0)
    digest = sha256()
    remaining = extent
    while remaining:
        expected = min(4 * 1024**2, remaining)
        block = source.read(expected)
        if len(block) != expected:
            raise GameAssetError('stream', 'Trails package source changed during digest')
        digest.update(block)
        remaining -= expected
    return extent, digest.digest()


def qualified_member(archive, name):
    if archive == SCRIPT and name.startswith('script_en/') and name.endswith('.dat'):
        return {'variant': 'scp'}
    if archive == TABLES and name == ACTIVE_MEMBER:
        return {'variant': 'active-voice'}
    label = PurePosixPath(name).name
    if archive == TABLES and name == f'table_en/{label}' and label in ui_wire.SCHEMAS:
        return {'variant': 'ui', 'member': label}
    return None


class TrailsStoryPackage:
    api_version = 2
    batch_read_api_version = 1
    codec_id = 'vn_falcom_trails:sky-first-english-story'
    version = '1.0.0'
    can_write = True
    variant = VARIANT
    script_path = SCRIPT
    tables_path = TABLES
    names_member = NAMES_MEMBER
    source_locale = 'en'

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': self.variant}:
            raise GameAssetError('config', 'Select the witnessed Trails English story package')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale != self.source_locale:
            raise GameAssetError('context', 'The Trails story package requires its exact source locale')

    def snapshot(self, sources, config, context):
        self.validate_context(config, context=context)
        if not isinstance(sources, Mapping) or set(sources) != {self.script_path, self.tables_path}:
            raise GameAssetError('sources', 'The Trails story package requires both exact stock script and table FPAC files')
        pins = tuple((name, *source_digest(sources[name])) for name in (self.script_path, self.tables_path))
        return Snapshot(pins, context)

    @staticmethod
    def member_settings(archive, member):
        return qualified_member(archive, member)

    @staticmethod
    def project_rows(raw, config):
        return codec.projection(raw, *codec.settings(config))

    @staticmethod
    def format_adapter(config):
        return codec.TrailsStoryFormat()

    def inspect(self, sources, config, *, context):
        baseline = self.snapshot(sources, config, context)
        try:
            directories = {}
            for archive, extent, _ in baseline.sources:
                sources[archive].seek(0)
                directories[archive], _, _ = fpac.directory(sources[archive], extent)
            names_row = next((row for row in directories[self.tables_path] if row.name == self.names_member), None)
            if names_row is None or not 0 < names_row.length <= table_wire.LIMIT:
                raise ValueError('Missing or oversized Trails name table')
            name_data = read_exact(sources[self.tables_path], names_row.offset, names_row.length)
            names, _ = table_wire.names(name_data)
            members = []
            for archive, rows in directories.items():
                for row in rows:
                    fmt = self.member_settings(archive, row.name)
                    if fmt is None or row.length == 0:
                        continue
                    limit = story_wire.LIMIT if archive == self.script_path else table_wire.LIMIT
                    if row.length > limit:
                        raise ValueError('Oversized Trails text member')
                    raw = read_exact(sources[archive], row.offset, row.length)
                    projected = self.project_rows(raw, fmt)
                    if not projected:
                        continue
                    prefix = codec.prefix_for(projected, names)
                    view = View(archive, row.offset, row.length, prefix, tuple(fmt.items()))
                    members.append(ArchiveMember(row.name, row.name, len(prefix) + len(raw), view))
        except (ValueError, StructError) as error:
            if isinstance(error, GameAssetError):
                raise
            raise GameAssetError('variant', 'Could not qualify the Trails story archive directory') from error
        if baseline != self.snapshot(sources, config, context):
            raise GameAssetError('conflict', 'Trails source archives changed during qualification')
        return ArchiveIndex(self.codec_id, tuple(members), baseline)

    def check(self, sources, index, config, context):
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id
                or self.snapshot(sources, config, context) != index.state):
            raise GameAssetError('conflict', 'Trails source archives changed since qualification')

    def projected(self, sources, member):
        view = member.state
        if (type(view) is not View or dict(view.config) != self.member_settings(view.archive, member.name)
                or member.key != member.name or member.size != len(view.prefix) + view.length):
            raise GameAssetError('contract', 'Trails projection metadata is invalid')
        return view.prefix + read_exact(sources[view.archive], view.offset, view.length)

    def read_member(self, sources, index, key, output, config, *, context):
        self.read_members(sources, index, (key,), lambda _key: nullcontext(output), config, context=context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        self.check(sources, index, config, context)
        if type(keys) is not tuple or len(set(keys)) != len(keys):
            raise GameAssetError('contract', 'Trails batch requires unique native member keys')
        for key in keys:
            value = self.projected(sources, index.member(key))
            with open_output(key) as output:
                if output.write(value) != len(value):
                    raise GameAssetError('stream', 'Trails package emitted an incomplete text projection')
        self.check(sources, index, config, context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        fresh = self.inspect(sources, config, context=context)
        if fresh != index or fresh.state != index.state or any(
                fresh.member(row.key).state != row.state for row in index.members):
            raise GameAssetError('conflict', 'Trails native export has a stale package view')
        if set(outputs) != {self.script_path, self.tables_path} or not isinstance(replacements, Mapping):
            raise GameAssetError('contract', 'Trails native export requires both FPAC output streams')
        changes = {self.script_path: {}, self.tables_path: {}}
        cumulative = 0
        for key, incoming in replacements.items():
            member = fresh.member(key)
            projection = self.projected(sources, member)
            config_ = dict(member.state.config)
            parser = self.format_adapter(config_)
            limit = table_wire.LIMIT + codec.MAX_ACTOR_BYTES + codec.HEADER.size
            size = incoming.seek(0, 2)
            cumulative += size
            if not 0 < size <= limit or cumulative > LIMIT_REPLACEMENTS:
                raise GameAssetError('limit', 'Trails replacements exceed their bound')
            received = read_exact(incoming, 0, size)
            if received == projection:
                continue
            try:
                before = parser.parse(projection, config_)
                after = parser.parse(received, config_)
                unchanged = tuple((row.key, row.speaker) for row in before.units)
                if unchanged != tuple((row.key, row.speaker) for row in after.units):
                    raise ValueError('Trails member keys or actors changed')
                edits = {old.key: new.source for old, new in zip(before.units, after.units, strict=True)
                         if old.source != new.source}
                if parser.render(before, edits, config_) != received:
                    raise ValueError('Trails data changed outside qualified text edits')
                changes[member.state.archive][member.name] = BytesIO(codec.native(received))
            except (ValueError, FormatError, StructError) as error:
                raise GameAssetError('replacement', 'Trails native replacement changed protected structure', key) from error
        try:
            for name, extent, _ in fresh.state.sources:
                plain_fpac_rebuild.rebuild_streams(sources[name], outputs[name], extent, changes[name])
        except (ValueError, OSError) as error:
            if isinstance(error, GameAssetError):
                raise
            raise GameAssetError('rebuild', 'Trails FPAC output could not be regenerated') from error
        self.check(sources, index, config, context)
