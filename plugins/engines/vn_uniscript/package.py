"""Physical source pair and read-only supporting tables for UniScript.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from hashlib import sha256

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError, NativePackageContext

from .format import (
    MAX_TEXT, charset_data, chars, project, unpack_projection, valid_edit, validate, values, check_controls,
)

PREFIX = 'BUSTAFELLOWS_Data/'
TEXT = PREFIX + 'StreamingAssets/sk_ep0_text_2.bytes'
SCRIPT = PREFIX + 'StreamingAssets/sk_ep0_script_2.bytes'
NAMES = PREFIX + 'StreamingAssets/sk_ep0_name_2.txt'
ASSEMBLY = PREFIX + 'Managed/Assembly-CSharp.dll'
LIMITS = {TEXT: MAX_TEXT, SCRIPT: 1024**2, NAMES: 8192, ASSEMBLY: 2 * 1024**2}
MEMBER = 'text.utxt'


def fail(code, message):
    raise GameAssetError(code, message)


def independent(streams):
    return len({id(stream) for stream in streams}) == len(streams)


def size(stream):
    stream.seek(0, 2)
    return stream.tell()


class BustafellowsPackage:
    api_version = 2
    codec_id = 'vn_uniscript:bustafellows-native-package'
    version = '1.0.0'
    can_write = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        try:
            validate(config)
        except FormatError as error:
            raise GameAssetError('config', 'Select the exact BUSTAFELLOWS native package') from error

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext:
            fail('context', 'UniScript requires a native host context')

    def capture(self, stream, limit):
        extent = size(stream)
        if not 1 <= extent <= limit:
            fail('limit', 'UniScript input exceeds its byte budget')
        stream.seek(0)
        parts = []
        for position in range(0, extent, 65536):
            self.check()
            expected = min(65536, extent - position)
            body = stream.read(expected)
            if type(body) is not bytes or len(body) != expected:
                fail('conflict', 'UniScript input changed during read')
            parts.append(body)
        if size(stream) != extent:
            fail('conflict', 'UniScript input size changed')
        return b''.join(parts)

    def snapshot(self, sources):
        if not isinstance(sources, Mapping) or set(sources) != set(LIMITS):
            fail('sources', 'Select the exact BUSTAFELLOWS source set')
        sources = dict(sources)
        if not independent(tuple(sources.values())):
            fail('stream', 'UniScript source streams must be independent')
        raw = {name: self.capture(sources[name], limit) for name, limit in LIMITS.items()}
        try:
            charset = charset_data(raw[ASSEMBLY])
        except FormatError as error:
            raise GameAssetError('metadata', 'Invalid native UniScript character map') from error
        body = project(raw[TEXT], raw[SCRIPT], raw[NAMES], charset)
        state = tuple((name, sha256(raw[name]).digest()) for name in LIMITS)
        index = ArchiveIndex(self.codec_id, (ArchiveMember('text', MEMBER, len(body)),), state)
        return index, raw, body

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        return self.snapshot(sources)[0]

    def checked(self, sources, index):
        fresh, raw, body = self.snapshot(sources)
        if (type(index) is not ArchiveIndex or fresh != index or fresh.state != index.state
                or any(index._members_by_key.get(member.key) is not member for member in index.members)):
            fail('conflict', 'UniScript physical sources changed')
        return raw, body

    def emit(self, stream, data):
        for position in range(0, len(data), 65536):
            self.check()
            part = data[position:position + 65536]
            if stream.write(part) != len(part):
                fail('stream', 'Incomplete UniScript output write')

    def read_member(self, sources, index, key, output, config, *, context):
        self.validate_context(config, context=context)
        if not independent((*sources.values(), output)):
            fail('stream', 'UniScript projection output must differ from its inputs')
        index.member(key)
        _, body = self.checked(sources, index)
        self.emit(output, body)
        self.checked(sources, index)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        self.validate_context(config, context=context)
        if (not isinstance(replacements, Mapping) or set(replacements) - {'text'}
                or not isinstance(outputs, Mapping) or set(outputs) != set(LIMITS)):
            fail('mapping', 'Invalid UniScript replacement or output mapping')
        raw, _ = self.checked(sources, index)
        sinks = tuple(outputs.values())
        if (not independent((*sources.values(), *sinks, *replacements.values()))
                or any(size(sink) for sink in sinks)):
            fail('stream', 'UniScript rebuild requires independent empty outputs')
        if replacements:
            try:
                native, script, names, charset = unpack_projection(
                    self.capture(replacements['text'], MAX_TEXT + 2 * 1024**2)
                )
                if (script, names, charset) != (raw[SCRIPT], raw[NAMES], charset_data(raw[ASSEMBLY])):
                    fail('metadata', 'UniScript replacement changed read-only metadata')
                mapping = chars(charset)
                baseline_rows, before = values(raw[TEXT], mapping)
                updated_rows, after = values(native, mapping)
                _, reserved = check_controls(script, names, before)
                check_controls(script, names, after)
                if any(baseline_rows[k] != updated_rows[k] for k in reserved):
                    fail('literal', 'Reserved UniScript key bytes changed')
                if any((not old.strip() and old != new) or not valid_edit(old, new)
                       for old, new in zip(before, after, strict=True)):
                    fail('literal', 'UniScript replacement changed native controls or omitted rows')
            except FormatError as error:
                raise GameAssetError('metadata', 'Invalid UniScript native replacement') from error
            raw[TEXT] = native
        for name, sink in outputs.items():
            self.emit(sink, raw[name])
        self.checked(sources, index)
