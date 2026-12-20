# SPDX-License-Identifier: GPL-3.0-only
"""Native preformat/DS-map marker pair, preserving source names and controls."""
from dataclasses import dataclass
from hashlib import sha256
from types import MappingProxyType
import re
from scriptneko.sdk import ArchiveIndex, ArchiveMember, NativePackageContext, GameAssetError, FormatError
from .native_safety import configuration, mapping, same
from .japanese_pair import aliases
from .preformat_literals import parse as parse_text, template, MAX_BYTES
from .preformat_markers import parse as parse_markers, verify, relocate

ID = 'vn_gamemaker_red_strings:preformat-markers-pair'
VARIANT = 'red-strings-native-preformat-dsmap402-pair-v1'
SUFFIX = {'en': 'en', 'ja': 'jp', 'pt': 'br', 'zh': 'ch', 'de': 'de', 'es': 'es', 'fr': 'fr', 'ru': 'ru'}
PATH = re.compile(r'text_(en|jp|br|ch|de|es|fr|ru)/(Club|Intro|Ltd|Supercontinent|Zen)/(?:[A-Za-z0-9_-]+/)?[A-Za-z0-9_.-]+\.ute\.preformat\Z')
CHUNK = 65536


def fail(code, message):
    raise GameAssetError(code, message)


@dataclass(frozen=True)
class Snapshot:
    files: tuple
    locale_pair: tuple


class PreformatMarkerPair:
    api_version, version, can_write, batch_read_api_version = 2, '1.0.0', True, 1
    codec_id = ID

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation is not None:
            if callable(self.cancellation):
                self.cancellation()
            else:
                self.cancellation.check()

    @staticmethod
    def config(config):
        try:
            value = configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Unstable preformat pair configuration') from error
        if set(value) != {'variant', 'preformat_file', 'marker_file', 'source_locale'} or value['variant'] != VARIANT:
            fail('config', 'Select the exact native preformat/marker pair variant')
        source, marker, locale = value['preformat_file'], value['marker_file'], value['source_locale']
        match = PATH.fullmatch(source)
        if locale not in SUFFIX or match is None or match[1] != SUFFIX[locale] or marker != source.removesuffix('.preformat') + '_markers.ini':
            fail('config', 'Native scene pair paths must match their explicit locale')
        return value

    def validate_config(self, config):
        self.config(config)

    def validate_context(self, config, *, context):
        value = self.config(config)
        if type(context) is not NativePackageContext or context.source_locale != value['source_locale']:
            fail('context', 'Project source locale must match the selected native text folder')

    def read(self, source):
        try:
            source.seek(0, 2)
            size = source.tell()
            if type(size) is not int or not 1 <= size <= MAX_BYTES:
                fail('limit', 'Native preformat/marker input exceeds512KiB')
            source.seek(0)
            parts = []
            for at in range(0, size, CHUNK):
                self.check()
                raw = source.read(min(CHUNK, size - at))
                if type(raw) is not bytes or len(raw) != min(CHUNK, size - at):
                    fail('stream', 'Native scene input is truncated')
                parts.append(raw)
            if source.read(1) != b'':
                fail('conflict', 'Native scene input grew during capture')
            return b''.join(parts)
        except (AttributeError, OSError, TypeError, ValueError) as error:
            if isinstance(error, GameAssetError):
                raise
            raise GameAssetError('stream', 'Cannot capture a native scene stream') from error

    def material(self, sources, config, context):
        value = self.config(config)
        self.validate_context(value, context=context)
        try:
            streams = mapping(sources, 2)
        except ValueError as error:
            raise GameAssetError('sources', 'Unstable native scene source mapping') from error
        names = (value['preformat_file'], value['marker_file'])
        if set(streams) != set(names) or aliases(streams[names[0]], streams[names[1]]):
            fail('sources', 'Supply exactly the independent native scene and marker files')
        originals = {n: self.read(streams[n]) for n in names}
        try:
            parse_text(originals[names[0]])
            verify(originals[names[0]], parse_markers(originals[names[1]]))
        except FormatError as error:
            raise GameAssetError(error.diagnostic.code, 'Unsupported native preformat/marker pair') from error
        state = Snapshot(tuple((n, len(originals[n]), sha256(originals[n]).digest()) for n in names),
                         (context.source_locale, context.target_locale))
        index = ArchiveIndex(ID, (ArchiveMember('scene', names[0], len(originals[names[0]])),), state)
        return streams, originals, index, value

    def close_sources(self, streams, originals):
        for name, expected in originals.items():
            if self.read(streams[name]) != expected:
                fail('conflict', 'Native scene source changed during callbacks')

    def inspect(self, sources, config, *, context):
        streams, originals, index, _ = self.material(sources, config, context)
        self.close_sources(streams, originals)
        return index

    def checked(self, sources, index, config, context):
        streams, originals, fresh, value = self.material(sources, config, context)
        if not same(index, fresh) or type(index._members_by_key) is not MappingProxyType or set(index._members_by_key) != {'scene'} or index._members_by_key['scene'] is not index.members[0]:
            fail('snapshot', 'Native scene snapshot or member lookup changed')
        return streams, originals, value

    def write(self, output, raw):
        for at in range(0, len(raw), CHUNK):
            self.check()
            block = raw[at:at + CHUNK]
            if output.write(block) != len(block):
                fail('stream', 'Short native scene output write')

    def read_member(self, sources, index, key, output, config, *, context):
        streams, originals, value = self.checked(sources, index, config, context)
        if type(key) is not str or key != 'scene' or any(aliases(output, s) for s in streams.values()):
            fail('stream', 'Unknown member or aliased scene output')
        self.write(output, originals[value['preformat_file']])
        self.close_sources(streams, originals)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        if type(keys) is not tuple or keys not in ((), ('scene',)) or not callable(open_output):
            fail('contract', 'A native scene batch has one unique ordered member')
        streams, originals, _ = self.checked(sources, index, config, context)
        for key in keys:
            with open_output(key) as output:
                self.read_member(streams, index, key, output, config, context=context)
        self.close_sources(streams, originals)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        streams, originals, value = self.checked(sources, index, config, context)
        try:
            targets, sinks = mapping(replacements, 1), mapping(outputs, 2)
        except ValueError as error:
            raise GameAssetError('mapping', 'Unstable native scene replacements or outputs') from error
        if set(targets) - {'scene'} or set(sinks) != set(streams):
            fail('sources', 'Native scene rebuild requires both original output files')
        all_streams = [*streams.values(), *targets.values(), *sinks.values()]
        if any(aliases(a, b) for i, a in enumerate(all_streams) for b in all_streams[i + 1:]):
            fail('stream', 'Native scene sources, targets and outputs must be independent')
        for sink in sinks.values():
            try:
                sink.seek(0, 2)
                if sink.tell() != 0:
                    fail('stream', 'Native scene outputs must initially be empty')
            except (AttributeError, OSError, TypeError, ValueError) as error:
                if isinstance(error, GameAssetError):
                    raise
                raise GameAssetError('stream', 'Cannot verify native scene output extent') from error
        result = dict(originals)
        if 'scene' in targets:
            candidate = self.read(targets['scene'])
            if self.read(targets['scene']) != candidate:
                fail('conflict', 'Native scene replacement changed during capture')
            try:
                before, after = parse_text(originals[value['preformat_file']]), parse_text(candidate)
                if template(before) != template(after):
                    fail('metadata', 'Native scene replacement changed controls or speaker identities')
                result[value['marker_file']] = relocate(originals[value['preformat_file']], candidate, originals[value['marker_file']])
            except FormatError as error:
                raise GameAssetError(error.diagnostic.code, 'Invalid native scene replacement') from error
            result[value['preformat_file']] = candidate
        self.close_sources(streams, originals)
        for name, sink in sinks.items():
            self.write(sink, result[name])
        self.close_sources(streams, originals)
        self.validate_context(value, context=context)
