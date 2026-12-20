# SPDX-License-Identifier: GPL-3.0-only
"""Exact unlocked RPYC/source dependency pair; no script evaluation or paths."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import md5, sha256
import io
import os
from types import MappingProxyType

from scriptneko.sdk import (ArchiveIndex, ArchiveMember, Cancellation, FormatError,
    GameAssetError, NativeFile, NativePackageContext, native_context_to_dict)
from .compiled import ASCII_INT_VARIANTS, ZODIAC_START_VARIANT, CompiledRpycLiterals, _frame
from .compiled_graph import parse_graph
from .compiled_ui import CompiledDisplayText

VARIANT = 'rpyc-7.4.1.1270-source-pair-v1'
DIALECT = 'rpyc-7.4.1.1270-unlocked-literals-v1'
START_VARIANT = 'rpyc-7.4.1.1270-source-pair-menu-start-say-v2'
BASE_UI_VARIANT = 'rpyc-7.4.1.1270-source-pair-zodiac-base-screen-v1'
BASE_SCREEN = 'game/screens.rpyc'
ZODIAC_NOTIFY_VARIANT = 'rpyc-7.4.1.1270-source-pair-zodiac-notify-v1'
TITLE_VARIANT = 'rpyc-7.4.1.1270-source-pair-zodiac-title-v1'
PROMPTS_VARIANT = 'rpyc-7.4.1.1270-source-pair-zodiac-prompts-v1'
TITLE_SOURCE = 'game/options.rpyc'
ZODIAC_COMMON_VARIANT = 'rpyc-7.4.1.1270-source-pair-zodiac-common-module-v1'
ARCADE_COMMON_VARIANT = 'rpyc-7.3.5.606-source-pair-arcade-common-module-v1'
ZODIAC_COMMON_FILES = ('game/tl/None/common.rpymc', 'game/tl/None/common.rpym')
PROMPT_SOURCES = frozenset(('game/scriptpart2.rpyc', 'game/snakeortigertime.rpyc', 'game/trueend1.rpyc'))
UI_VARIANTS = frozenset((BASE_UI_VARIANT, TITLE_VARIANT, PROMPTS_VARIANT, ZODIAC_NOTIFY_VARIANT, ZODIAC_COMMON_VARIANT, ARCADE_COMMON_VARIANT))
DIALECTS = MappingProxyType({
    VARIANT: DIALECT, START_VARIANT: ZODIAC_START_VARIANT, BASE_UI_VARIANT: ZODIAC_START_VARIANT,
    TITLE_VARIANT: ZODIAC_START_VARIANT, PROMPTS_VARIANT: ZODIAC_START_VARIANT,
    ZODIAC_NOTIFY_VARIANT: ZODIAC_START_VARIANT, ZODIAC_COMMON_VARIANT: ZODIAC_START_VARIANT,
    ARCADE_COMMON_VARIANT: 'rpyc-7.3.5.606-unlocked-literals-menu-start-say-percent-s-v5',
})
CID = 'vn_renpy_container:rpyc-source-pair'
MAX_COMPILED, MAX_SOURCE, CHUNK = 64 * 1024**2, 16 * 1024**2, 65536


def fail(code, message):
    raise GameAssetError(code, message)


def mapping(value, maximum):
    try:
        if not isinstance(value, Mapping) or not 0 <= len(value) <= maximum:
            fail('mapping', 'RPYC pair requires a bounded mapping')
        declared, result, size = len(value), {}, 0
        for ordinal, pair in enumerate(value.items()):
            if ordinal >= maximum or type(pair) not in (tuple, list) or len(pair) != 2:
                fail('mapping', 'RPYC pair mapping item count differs')
            key, item = pair
            if type(key) is not str or key in result:
                fail('mapping', 'RPYC pair keys must be unique exact strings')
            size += len(key)
            if size > 8192:
                fail('limit', 'RPYC pair mapping keys exceed their bound')
            result[key] = item
        if len(result) != declared:
            fail('mapping', 'RPYC pair mapping changed during capture')
        return result
    except (AttributeError, OSError, TypeError, ValueError, OverflowError) as error:
        if isinstance(error, GameAssetError):
            raise
        raise GameAssetError('mapping', 'RPYC pair mapping cannot be captured') from error


def configuration(value):
    config = mapping(value, 3)
    if (set(config) != {'variant', 'compiled_file', 'source_file'} or type(config['variant']) is not str or config['variant'] not in DIALECTS
            or any(type(config[key]) is not str or not 1 <= len(config[key]) <= 4096
                   for key in ('compiled_file', 'source_file'))):
        fail('config', 'Select the exact7.4.1 compiled/source dependency configuration')
    compiled, source = config['compiled_file'], config['source_file']
    NativeFile(compiled); NativeFile(source)
    if config['variant'] in (ZODIAC_COMMON_VARIANT, ARCADE_COMMON_VARIANT):
        if (compiled, source) != ZODIAC_COMMON_FILES:
            fail('config', 'Select the exact default engine translation module pair')
        return config
    if not compiled.endswith('.rpyc') or source != compiled[:-1] or not source.endswith('.rpy'):
        fail('config', 'The required source must be the exact corresponding .rpy file')
    if config['variant'] in (BASE_UI_VARIANT, ZODIAC_NOTIFY_VARIANT) and compiled != BASE_SCREEN:
        fail('config', 'Select the exact Zodiac base screen source pair')
    if config['variant'] == TITLE_VARIANT and compiled != TITLE_SOURCE:
        fail('config', 'Select the exact Zodiac options source pair')
    if config['variant'] == PROMPTS_VARIANT and compiled not in PROMPT_SOURCES:
        fail('config', 'Select an exact Zodiac story source pair with input prompts')
    return config


def normalized_source_md5(raw):
    if type(raw) is not bytes or len(raw) > MAX_SOURCE:
        fail('limit', 'RPY dependency requires bounded immutable bytes')
    try:
        text = raw.decode('utf-8', 'strict').replace('\r\n', '\n').replace('\r', '\n')
        return md5(text.encode('utf-8'), usedforsecurity=False).digest()
    except UnicodeError as error:
        raise GameAssetError('encoding', 'RPY dependency must satisfy the exact loader UTF8 contract') from error


def aliases(first, second):
    if first is second:
        return True
    try:
        a, b = first.fileno(), second.fileno()
    except (AttributeError, io.UnsupportedOperation):
        return False
    except (OSError, TypeError, ValueError) as error:
        raise GameAssetError('stream', 'Native pair stream identity cannot be checked') from error
    if type(a) is not int or type(b) is not int or min(a, b) < 0:
        fail('stream', 'Native pair file descriptor is invalid')
    try:
        left, right = os.fstat(a), os.fstat(b)
    except OSError as error:
        raise GameAssetError('stream', 'Native pair descriptor identity cannot be read') from error
    return a == b or bool(left.st_ino and right.st_ino and (left.st_dev, left.st_ino) == (right.st_dev, right.st_ino))


@dataclass(frozen=True, slots=True)
class Snapshot:
    variant: str
    compiled_name: str
    source_name: str
    compiled_sha256: bytes
    source_sha256: bytes
    compiled_bytes: int
    source_bytes: int
    source_md5: bytes


def shape(index):
    try:
        if type(index) is not ArchiveIndex or type(index.codec_id) is not str or index.codec_id != CID or type(index.api_version) is not int or index.api_version != 1:
            fail('index', 'RPYC pair index has a foreign identity')
        state, members = index.state, index.members
        if type(state) is not Snapshot or type(members) is not tuple or len(members) != 2:
            fail('index', 'RPYC pair index has a foreign snapshot')
        values = tuple(object.__getattribute__(state, name) for name in Snapshot.__dataclass_fields__)
        if (any(type(value) is not str for value in values[:3]) or state.variant not in DIALECTS
                or any(type(value) is not bytes or len(value) != 32 for value in values[3:5])
                or type(state.compiled_bytes) is not int or not 62 <= state.compiled_bytes <= MAX_COMPILED
                or type(state.source_bytes) is not int or not 0 <= state.source_bytes <= MAX_SOURCE
                or type(state.source_md5) is not bytes or len(state.source_md5) != 16):
            fail('index', 'RPYC pair snapshot primitive fields differ')
        rows = []
        for member in members:
            if (type(member) is not ArchiveMember or type(member.key) is not str or type(member.name) is not str
                    or type(member.size) is not int or member.state is not None):
                fail('index', 'RPYC pair member fields differ')
            rows.append((member.key, member.name, member.size))
        if rows != [('compiled', state.compiled_name, state.compiled_bytes), ('source', state.source_name, state.source_bytes)]:
            fail('index', 'RPYC pair member identities differ')
        return index.codec_id, index.api_version, values, tuple(rows)
    except AttributeError as error:
        raise GameAssetError('index', 'RPYC pair snapshot is missing a required field') from error


def capture_index(index):
    signature = shape(index)
    try:
        lookup = object.__getattribute__(index, '_members_by_key')
        if type(lookup) is not MappingProxyType:
            fail('index', 'RPYC pair lookup is not its immutable table')
        table = mapping(lookup, 2)
        if set(table) != {'compiled', 'source'} or any(table[key] is not member for key, member in zip(('compiled', 'source'), index.members, strict=True)):
            fail('index', 'RPYC pair lookup does not match its members')
        seal = signature, lookup
        unchanged(index, seal)
        return seal
    except AttributeError as error:
        raise GameAssetError('index', 'RPYC pair lookup is missing') from error


def unchanged(index, seal):
    try:
        if shape(index) != seal[0] or object.__getattribute__(index, '_members_by_key') is not seal[1]:
            fail('index', 'RPYC pair public snapshot changed during callbacks')
    except AttributeError as error:
        raise GameAssetError('index', 'RPYC pair snapshot disappeared during callbacks') from error


class PairedRpycSourceCodec:
    api_version, codec_id, version, can_write = 2, CID, '1.0.0', True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()

    def check(self):
        self.cancellation.check()

    @staticmethod
    def validate_config(config):
        configuration(config)

    def validate_context(self, config, *, context):
        configuration(config)
        if type(context) is not NativePackageContext:
            fail('context', 'RPYC dependency packages require explicit native context')
        try:
            native_context_to_dict(context)
        except AttributeError as error:
            raise GameAssetError('context', 'Native pair context is missing a required field') from error

    def inputs(self, sources, config, context):
        config = configuration(config)
        self.validate_context(config, context=context)
        streams = mapping(sources, 2)
        if set(streams) != {config['compiled_file'], config['source_file']}:
            fail('sources', 'Supply exactly both required RPYC and RPY native files')
        if aliases(*streams.values()):
            fail('stream', 'Compiled and source dependencies must be distinct streams')
        return streams, config

    def size(self, stream, maximum):
        try:
            self.check(); saved = stream.tell(); stream.seek(0, 2)
            size = stream.tell(); stream.seek(saved)
        except InterruptedError:
            raise
        except (AttributeError, OSError, TypeError, ValueError, OverflowError) as error:
            if isinstance(error, GameAssetError): raise
            raise GameAssetError('stream', 'RPYC pair requires bounded seekable streams') from error
        if type(size) is not int or not 0 <= size <= maximum:
            fail('limit', 'RPYC pair native file exceeds its explicit size bound')
        return size

    def read(self, stream, maximum):
        size = self.size(stream, maximum); output = bytearray()
        try:
            while len(output) < size:
                self.check(); stream.seek(len(output))
                count = min(CHUNK, size - len(output)); raw = stream.read(count)
                if type(raw) is not bytes or not 0 < len(raw) <= count:
                    fail('stream', 'RPYC pair source violates its binary range')
                output.extend(raw)
        except InterruptedError:
            raise
        except (AttributeError, OSError, TypeError, ValueError, OverflowError) as error:
            if isinstance(error, GameAssetError): raise
            raise GameAssetError('stream', 'RPYC pair source cannot be read') from error
        if self.size(stream, maximum) != size:
            fail('conflict', 'RPYC pair native source size changed')
        return bytes(output)

    def call_format(self, method, *args, **kwargs):
        try:
            return method(*args, **kwargs)
        except FormatError as error:
            raise GameAssetError(error.diagnostic.code, 'RPYC pair does not satisfy the exact inert compiled contract') from error

    def stable(self, streams, config, raw):
        for name, maximum in ((config['compiled_file'], MAX_COMPILED), (config['source_file'], MAX_SOURCE)):
            if self.read(streams[name], maximum) != raw[name]:
                fail('conflict', 'RPYC pair native source changed during operation')

    def adapter_config(self, config):
        dialect = DIALECTS[config['variant']]
        if config['variant'] in UI_VARIANTS:
            projection = 'all' if config['variant'] == PROMPTS_VARIANT else 'ui-only'
            options = {'variant': dialect, 'projection': projection}
            if config['variant'] == ZODIAC_NOTIFY_VARIANT:
                options['zodiac_notify_literals'] = True
            return CompiledDisplayText(self.cancellation), options
        return CompiledRpycLiterals(self.cancellation), {'variant': dialect}

    def validate_base_screen(self, adapter, config, original, candidate):
        edited = self.call_format(adapter.parse, candidate, config)
        baseline = [(unit.key, unit.order, unit.speaker, unit.target) for unit in original.units]
        if baseline != [(unit.key, unit.order, unit.speaker, unit.target) for unit in edited.units]:
            fail('opaque_change', 'RPYC screen replacement changed literal identities')
        changes = {before.key: after.source for before, after in zip(original.units, edited.units, strict=True)
                   if before.source != after.source}
        expected = self.call_format(adapter.render, original, changes, config)
        if candidate != expected:
            fail('opaque_change', 'RPYC screen replacement must preserve all nonliteral native bytes')

    def fresh(self, streams, config):
        compiled, source = config['compiled_file'], config['source_file']
        raw = {compiled: self.read(streams[compiled], MAX_COMPILED), source: self.read(streams[source], MAX_SOURCE)}
        self.stable(streams, config, raw)
        adapter, adapter_config = self.adapter_config(config)
        document = self.call_format(adapter.parse, raw[compiled], adapter_config)
        digest = normalized_source_md5(raw[source])
        if raw[compiled][-16:] != digest:
            fail('source_digest', 'Compiled file does not match the required normalized source dependency')
        state = Snapshot(config['variant'], compiled, source, sha256(raw[compiled]).digest(), sha256(raw[source]).digest(),
            len(raw[compiled]), len(raw[source]), digest)
        index = ArchiveIndex(CID, (ArchiveMember('compiled', compiled, len(raw[compiled])),
            ArchiveMember('source', source, len(raw[source]))), state)
        self.stable(streams, config, raw)
        return index, raw, document

    def inspect(self, sources, config, *, context):
        streams, config = self.inputs(sources, config, context)
        return self.fresh(streams, config)[0]

    def checked(self, streams, index, config, seal):
        fresh, raw, document = self.fresh(streams, config)
        if shape(fresh) != seal[0]:
            fail('conflict', 'RPYC pair sources or configuration differ from the native snapshot')
        unchanged(index, seal)
        return raw, document

    def write(self, output, raw):
        try:
            for offset in range(0, max(1, len(raw)), CHUNK):
                self.check(); block = raw[offset:offset + CHUNK]
                written = output.write(block)
                if type(written) is not int or written != len(block):
                    fail('stream', 'RPYC pair output rejected a complete block')
        except InterruptedError:
            raise
        except (AttributeError, OSError, TypeError, ValueError, OverflowError) as error:
            if isinstance(error, GameAssetError): raise
            raise GameAssetError('stream', 'RPYC pair output cannot be written') from error

    def read_member(self, sources, index, member_key, output, config, *, context):
        seal = capture_index(index)
        if type(member_key) is not str or member_key not in ('compiled', 'source'):
            fail('unknown_member', 'RPYC pair member is absent')
        streams, config = self.inputs(sources, config, context)
        unchanged(index, seal)
        raw, _document = self.checked(streams, index, config, seal)
        if any(aliases(output, stream) for stream in streams.values()) or self.size(output, MAX_COMPILED) != 0:
            fail('stream', 'RPYC pair member output must be separate and empty')
        selected = config['compiled_file' if member_key == 'compiled' else 'source_file']
        self.write(output, raw[selected])
        unchanged(index, seal); self.stable(streams, config, raw); unchanged(index, seal)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        seal = capture_index(index)
        streams, config = self.inputs(sources, config, context)
        changes, outputs = mapping(replacements, 2), mapping(outputs, 2)
        unchanged(index, seal)
        if set(outputs) != set(streams):
            fail('sources', 'RPYC pair rebuild requires both exact physical outputs')
        if set(changes) - {'compiled'}:
            fail('read_only' if 'source' in changes else 'unknown_member', 'The source dependency cannot be replaced')
        all_streams = [*streams.values(), *outputs.values(), *changes.values()]
        if any(aliases(a, b) for i, a in enumerate(all_streams) for b in all_streams[i + 1:]):
            fail('stream', 'RPYC pair source, replacement and output streams must be distinct')
        for output in outputs.values():
            if self.size(output, MAX_COMPILED) != 0:
                fail('stream', 'RPYC pair native outputs must be empty')
        raw, document = self.checked(streams, index, config, seal)
        compiled, source = config['compiled_file'], config['source_file']
        target = raw[compiled]
        if changes:
            target = self.read(changes['compiled'], MAX_COMPILED)
            if self.read(changes['compiled'], MAX_COMPILED) != target:
                fail('conflict', 'RPYC replacement changed during capture')
            if target[-16:] != raw[compiled][-16:]:
                fail('source_digest', 'RPYC replacement changed the required source dependency')
            adapter, adapter_config = self.adapter_config(config)
            if config['variant'] in UI_VARIANTS:
                self.validate_base_screen(adapter, adapter_config, document, target)
            else:
                self.validate_legacy_literals(adapter, adapter_config, document, target)
        unchanged(index, seal); self.stable(streams, config, raw); unchanged(index, seal)
        self.write(outputs[compiled], target)
        self.write(outputs[source], raw[source])
        unchanged(index, seal); self.stable(streams, config, raw); unchanged(index, seal)

    def validate_legacy_literals(self, adapter, config, document, target):
        self.call_format(adapter.parse, target, config)
        # Empty/control-only literals legitimately have no public Unit. Read
        # only the baseline adapter's proven inert node IDs, then require
        # exact equality to its canonical span writer. No candidate graph
        # edge or unknown instruction authorizes an additional edit.
        dialect = config['variant']
        frame = self.call_format(_frame, target, dialect)
        graph = self.call_format(parse_graph, frame.payload, self.cancellation,
            symbolic_items=True, ascii_int=dialect in ASCII_INT_VARIANTS)
        translations = {}
        for unit, span in zip(document.units, document.state.spans, strict=True):
            self.check()
            if not 0 <= span.node < len(graph.nodes):
                fail('opaque_change', 'RPYC replacement lost a proven literal node')
            node = graph.nodes[span.node]
            if node.kind != 'unicode' or type(node.value) is not str:
                fail('opaque_change', 'RPYC replacement changed a proven literal kind')
            if node.value != unit.source:
                translations[unit.key] = node.value
        expected = self.call_format(adapter.render, document, translations, config)
        if target != expected:
            fail('opaque_change', 'RPYC replacement must preserve all nonliteral native bytes')
