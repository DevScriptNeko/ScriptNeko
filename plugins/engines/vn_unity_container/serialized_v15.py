# SPDX-License-Identifier: GPL-3.0-only
"""Independent exact v15 player transport; legacy native fields stay native.

The v17/v21/v22 provider is unchanged. Functional format facts and independent
v15 parser qualification are recorded separately; no game code is evaluated.
"""
from collections.abc import Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, fields
from hashlib import sha256
import gc
import struct
import tempfile
from types import MappingProxyType

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .archive import _aliases, _size, _write
from .freeze import configuration as capture_configuration, mapping as capture_mapping
from .serialized import SerializedArchiveCodec, ObjectRecord, Snapshot as CommonSnapshot
from .snapshot import same
from . import v15_wire

VARIANT = 'serialized-v15-534f1-windows-target5-v1'
VERSION = '5.3.4f1'
MAX_FILE, MAX_MEMBERS = 64 * 1024**2, 4096


def fail(code, message): raise GameAssetError(code, message)


@dataclass(frozen=True)
class Snapshot(CommonSnapshot):
    source_sha256: str


def instance(value, kind):
    if type(value) is not kind:
        fail('snapshot', 'Exact v15 typed instance kind changed')
    raw = object.__getattribute__(value, '__dict__')
    names = tuple(field.name for field in fields(kind))
    if type(raw) is not dict or len(raw) != len(names) or any(type(key) is not str for key in raw) or set(raw) != set(names):
        fail('snapshot', 'Exact v15 typed instance fields changed')
    return tuple(raw[name] for name in names)


def native_lookup(value):
    if type(value) is not MappingProxyType:
        fail('snapshot', 'Exact v15 lookup is not its canonical mapping proxy')
    refs = gc.get_referents(value)
    if len(refs) != 1 or type(refs[0]) is not dict:
        fail('snapshot', 'Exact v15 lookup cannot wrap a callback-bearing mapping')
    return refs[0]


def private_index(index):
    """Callback-free capture of the closed graph, including default fields."""
    codec_id, members, state, api_version, lookup = instance(index, ArchiveIndex)
    values = instance(state, Snapshot)
    if (type(codec_id) is not str or codec_id != V15SerializedArchiveCodec.codec_id
            or type(api_version) is not int or api_version != 1 or type(members) is not tuple
            or len(members) > MAX_MEMBERS or type(lookup) is not MappingProxyType):
        fail('snapshot', 'Exact v15 archive graph shape changed')
    lookup = native_lookup(lookup)
    if len(lookup) != len(members): fail('snapshot', 'Exact v15 lookup member count changed')
    if (any(type(value) is not int for value in (state.size, state.format, state.target, state.data_offset, state.header_size))
            or not 20 <= state.size <= MAX_FILE or state.format != 15 or state.target != 5 or state.header_size != 20
            or not 20 <= state.data_offset <= v15_wire.MAX_PREFIX
            or type(state.unity_version) is not str or state.unity_version != VERSION
            or type(state.metadata) is not bytes or len(state.metadata) > v15_wire.MAX_PREFIX
            or type(state.prefix) is not bytes or len(state.prefix) != state.data_offset
            or type(state.source_sha256) is not str or len(state.source_sha256) != 64
            or any(c not in '0123456789abcdef' for c in state.source_sha256)
            or type(state.records) is not tuple or len(state.records) != len(members)):
        fail('snapshot', 'Exact v15 native state exceeds its closed shape')
    records = []
    for record in state.records:
        row = instance(record, ObjectRecord)
        if any(type(value) is not int or not -(1 << 63) <= value < (1 << 64) for value in row):
            fail('snapshot', 'Exact v15 numeric object fields changed')
        records.append(ObjectRecord(*row))
    copied = []
    if any(type(key) is not str for key in lookup):
        fail('snapshot', 'Exact v15 member lookup contains a foreign key')
    for number, member in enumerate(members):
        key, name, size, record = instance(member, ArchiveMember)
        if (type(key) is not str or len(key) > 80 or type(name) is not str or len(name) > 256
                or type(size) is not int or not 0 <= size <= MAX_FILE
                or record is not state.records[number] or lookup.get(key) is not member):
            fail('snapshot', 'Exact v15 member aliases or typed fields changed')
        copied.append(ArchiveMember(key, name, size, records[number]))
    if set(lookup) != {member.key for member in copied}:
        fail('snapshot', 'Exact v15 member lookup differs from its tuple')
    private = Snapshot(*values[:-2], tuple(records), values[-1])
    return ArchiveIndex(codec_id, tuple(copied), private, api_version)


def unchanged(original, captured):
    if not same(private_index(original), captured):
        fail('snapshot', 'Caller v15 snapshot changed during operation callbacks')


class V15SerializedArchiveCodec(SerializedArchiveCodec):
    api_version = 1
    codec_id = 'vn_unity_container:serialized-v15-534f1'
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'unity_version'}
                or type(config['variant']) is not str or config['variant'] != VARIANT
                or type(config['unity_version']) is not str or config['unity_version'] != VERSION):
            fail('config', 'Select the exact qualified5.3.4f1 v15 Windows player variant')

    @staticmethod
    def name(record):
        identity = ('n' if record.path_id < 0 else 'p') + str(abs(record.path_id))
        extension = '.object'
        if record.type_id >= 0:
            extension = '.textasset' if record.class_id == 49 else '.texture2d' if record.class_id == 28 else extension
        return f'class-{record.class_id}/path-{identity}{extension}'

    def inspect(self, source, config):
        try: config = capture_configuration(config)
        except ValueError as error: raise GameAssetError('config', 'Exact v15 configuration cannot be captured') from error
        self.validate_config(config); self.check()
        size = _size(source)
        if not 20 <= size <= MAX_FILE: fail('limit', 'Exact v15 source exceeds its64MiB budget')
        initial = self.read(source, 0, 20)
        meta_size, declared, version, data_offset = struct.unpack_from('>4I', initial)
        if (version != 15 or declared != size or initial[16:20] != bytes(4)
                or not 0 < meta_size <= data_offset - 20 <= v15_wire.MAX_PREFIX - 20 or data_offset > size):
            fail('variant', 'Exact v15 header/metadata/source bounds differ')
        prefix = self.read(source, 0, data_offset)
        spec = {'metadata_size': meta_size, 'physical_bytes': size, 'data_offset': data_offset}
        try: facts = v15_wire.parse(prefix, spec)
        except v15_wire.Refusal as error: raise GameAssetError('metadata', 'Exact v15 native metadata refused: ' + error.code) from error
        if facts['exact_unity_label'] != VERSION or facts['target'] != 5 or facts['type_trees_enabled']:
            fail('variant', 'Only exact5.3.4f1 target5 v15 player metadata without trees is admitted')
        records = tuple(ObjectRecord(row[0], row[1], row[2], row[3], row[4], row[5], row[8], row[9])
            for row in facts['all_numeric_object_rows'])
        digest = sha256()
        for block in self.blocks(source, 0, size): digest.update(block)
        if _size(source) != size or self.read(source, 0, data_offset) != prefix:
            fail('conflict', 'Exact v15 source changed during inspection')
        state = Snapshot(size, 15, VERSION, 5, data_offset, 20, prefix[20:20 + meta_size], prefix,
            records, digest.hexdigest())
        members = tuple(ArchiveMember(f'object-{record.ordinal:06d}', self.name(record), record.size, record)
            for record in records)
        return ArchiveIndex(self.codec_id, members, state)

    def checked(self, source, index, config):
        captured = private_index(index)
        fresh = self.inspect(source, config)
        if not same(captured, fresh): fail('conflict', 'Exact v15 snapshot differs from fresh native bytes')
        return fresh

    @contextmanager
    def frozen_source(self, source, index, config):
        self.checked(source, index, config)
        with tempfile.SpooledTemporaryFile(max_size=1024**2) as owned:
            digest = sha256()
            for block in self.blocks(source, 0, index.state.size):
                _write(owned, block); digest.update(block)
            if digest.hexdigest() != index.state.source_sha256 or _size(source) != index.state.size:
                fail('conflict', 'Exact v15 source changed while freezing its private bytes')
            self.checked(source, index, config)
            yield owned

    def read_member(self, source, index, member_key, output, config):
        original, index = index, private_index(index)
        try: config = capture_configuration(config)
        except ValueError as error: raise GameAssetError('config', 'Exact v15 read configuration cannot be captured') from error
        self.validate_config(config)
        unchanged(original, index)
        if type(member_key) is not str or len(member_key) > 80 or _aliases(source, output):
            fail('stream', 'Exact v15 member output must differ from source')
        with self.frozen_source(source, index, config) as owned:
            unchanged(original, index)
            super().read_member(owned, index, member_key, output, config)
        self.checked(source, index, config)
        unchanged(original, index)

    def rebuild(self, source, index, replacements, output, config):
        original, index = index, private_index(index)
        try:
            config = capture_configuration(config)
            unchanged(original, index)
            replacements = capture_mapping(replacements, MAX_MEMBERS)
        except ValueError as error: raise GameAssetError('mapping', 'Exact v15 rebuild mappings cannot be captured') from error
        self.validate_config(config)
        unchanged(original, index)
        if (_aliases(source, output) or any(_aliases(value, source) or _aliases(value, output) for value in replacements.values())):
            fail('stream', 'Exact v15 rebuild streams must be independent')
        # Freeze all caller replacement streams within one aggregate bound
        # before source/output callbacks can alter their size or contents.
        with ExitStack() as resources:
            private, total = {}, 0
            for key, incoming in replacements.items():
                if type(key) is not str or len(key) > 80:
                    fail('unknown_member', 'Exact v15 replacement key exceeds its bound')
                index.member(key)
                count = _size(incoming)
                if count > MAX_FILE - total:
                    fail('limit', 'Exact v15 aggregate replacements exceed64MiB')
                total += count
                frozen = resources.enter_context(tempfile.SpooledTemporaryFile(max_size=1024**2))
                digest = sha256()
                for block in self.blocks(incoming, 0, count):
                    _write(frozen, block); digest.update(block)
                repeated = sha256()
                for block in self.blocks(incoming, 0, count): repeated.update(block)
                if _size(incoming) != count or repeated.digest() != digest.digest():
                    fail('conflict', 'Exact v15 replacement changed while freezing')
                private[key] = frozen
            with self.frozen_source(source, index, config) as owned:
                unchanged(original, index)
                super().rebuild(owned, index, private, output, config)
        self.checked(source, index, config)
        unchanged(original, index)
