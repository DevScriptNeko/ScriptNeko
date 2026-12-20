# SPDX-License-Identifier: GPL-3.0-only
"""Route the exact Highway Blossoms script archive through the chosen source locale."""
from contextlib import contextmanager
from dataclasses import dataclass
from types import MappingProxyType

from scriptneko.sdk import ArchiveIndex, Cancellation, GameAssetError, NativePackageContext, native_context_to_dict

from .archive import RPA3ArchiveCodec, VARIANT as RPA_VARIANT, aliases, fail, length
from .loader_package import capture


CID = 'vn_renpy_container:highway-blossoms-script-routes'
SCRIPT = 'game/script.rpa'
MARKER = 'game/script_version.txt'
MARKER_SHA = '68c38284226473c95a32cbaad477ee7a8d5376b2615f1a0dc31177061ff967f7'
CONFIG = {'variant': 'highway-blossoms-8.1.3-script-rpa-routes-v1'}
RPA_CONFIG = {'variant': RPA_VARIANT}
ROUTES = MappingProxyType({'en': None, 'fr': 'tl/fr/', 'ru': 'tl/russian/', 'zh-Hans': 'tl/chinese/'})


@dataclass(frozen=True, slots=True)
class Snapshot:
    locale: str
    native: ArchiveIndex


def selected(locale, native, routes):
    if locale == 'en':
        return tuple(member for member in native.members
                     if not member.name.endswith('.rpyc') or not member.name.startswith('tl/'))
    return tuple(member for member in native.members
                 if not member.name.endswith('.rpyc') or member.name in routes[locale])


def admitted(config):
    options = capture(config, 2)
    if set(options) != {'variant', 'source_members'} or options['variant'] != CONFIG['variant']:
        fail('config', 'Expected the exact Highway Blossoms script routes')
    members = capture(options['source_members'], 3)
    if set(members) != set(ROUTES) - {'en'}:
        fail('config', 'Expected the three qualified translated route manifests')
    for locale, paths in members.items():
        if (type(paths) not in (list, tuple) or not 1 <= len(paths) <= 128
                or any(type(path) is not str or not path.startswith(ROUTES[locale])
                       or not path.endswith('.rpyc') or any(token in path for token in ('..', '*', '?', '[', '\\'))
                       for path in paths) or tuple(paths) != tuple(sorted(set(paths)))):
            fail('config', 'Expected exact compiled member names for the selected locale')
    return {locale: frozenset(paths) for locale, paths in members.items()}


class HighwayScriptRoutes:
    api_version = 2
    codec_id = CID
    version = '1.0.0'
    can_write = True
    batch_read_api_version = 1

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()
        self.native = RPA3ArchiveCodec(self.cancellation)

    @staticmethod
    def validate_config(config):
        admitted(config)

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext:
            fail('context', 'Explicit native context required')
        native_context_to_dict(context)
        if context.source_locale not in ROUTES:
            fail('source_locale', 'Select English, French, Russian or Simplified Chinese')

    def inputs(self, sources, config, context):
        self.validate_context(config, context=context)
        streams = capture(sources, 2)
        if set(streams) != {SCRIPT, MARKER} or aliases(streams[SCRIPT], streams[MARKER]):
            fail('sources', 'Expected distinct script archive and script release marker')
        self.marker(streams[MARKER])
        return streams

    def marker(self, stream, output=None):
        size = length(stream)
        if not 0 < size <= 1024:
            fail('source_fingerprint', 'Unexpected script release marker extent')
        if self.native.copy(stream, 0, size, output).hex() != MARKER_SHA:
            fail('source_fingerprint', 'Unexpected script release marker contents')

    def checked(self, index, locale, routes):
        if (type(index) is not ArchiveIndex or index.codec_id != CID or index.api_version != 1
                or type(index.state) is not Snapshot or index.state.locale != locale
                or type(index.state.native) is not ArchiveIndex or index.state.native.codec_id != self.native.codec_id
                or type(index._members_by_key) is not MappingProxyType
                or len(index._members_by_key) != len(index.members)):
            fail('index', 'Script route snapshot changed')
        native = index.state.native
        visible = selected(locale, native, routes)
        if len(visible) != len(index.members) or any(
                actual is not old or index._members_by_key.get(actual.key) is not actual
                for actual, old in zip(index.members, visible, strict=True)):
            fail('index', 'Script route membership changed')
        return native

    def inspect(self, sources, config, *, context):
        streams = self.inputs(sources, config, context)
        native = self.native.inspect(streams[SCRIPT], RPA_CONFIG)
        routes = admitted(config)
        visible = selected(context.source_locale, native, routes)
        if context.source_locale in routes and not routes[context.source_locale] <= {member.name for member in visible}:
            fail('sources', 'The exact translated script scope is absent')
        return ArchiveIndex(CID, visible, Snapshot(context.source_locale, native))

    def read_member(self, sources, index, member_key, output, config, *, context):
        @contextmanager
        def factory(_key):
            yield output
        self.read_members(sources, index, (member_key,), factory, config, context=context)

    def read_members(self, sources, index, member_keys, open_output, config, *, context):
        streams = self.inputs(sources, config, context)
        routes = admitted(config)
        native = self.checked(index, context.source_locale, routes)
        if type(member_keys) is not tuple or len(member_keys) > len(index.members) or not callable(open_output):
            fail('contract', 'Expected bounded keys and output factory for the active route')
        for key in member_keys:
            index.member(key)

        @contextmanager
        def guarded(key):
            with open_output(key) as output:
                if any(aliases(output, stream) for stream in streams.values()):
                    fail('stream', 'Member output must be separate from all inputs')
                yield output

        self.native.read_members(streams[SCRIPT], native, member_keys, guarded, RPA_CONFIG)
        self.marker(streams[MARKER])
        if self.checked(index, context.source_locale, admitted(config)) is not native:
            fail('index', 'Script route snapshot changed during read')

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        streams = self.inputs(sources, config, context)
        routes = admitted(config)
        native = self.checked(index, context.source_locale, routes)
        results = capture(outputs, 2)
        edits = capture(replacements, len(index.members))
        if set(results) != set(streams) or not edits.keys() <= index._members_by_key.keys():
            fail('sources', 'Only active route members can be edited')
        left, right = results[SCRIPT], results[MARKER]
        if (aliases(left, right) or any(aliases(out, body) for out in results.values()
               for body in (*streams.values(), *edits.values()))
                or any(length(out) or out.tell() for out in results.values())):
            fail('stream', 'Script route outputs must be distinct empty streams')
        self.native.rebuild(streams[SCRIPT], native, edits, left, RPA_CONFIG)
        self.marker(streams[MARKER], right)
        if self.checked(index, context.source_locale, admitted(config)) is not native:
            fail('index', 'Script route snapshot changed during rebuild')
