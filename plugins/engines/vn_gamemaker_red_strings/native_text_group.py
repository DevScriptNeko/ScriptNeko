# SPDX-License-Identifier: GPL-3.0-only
"""One native localization closure: tables, original UTE and cached scene pairs.

Existing caches are edited in place and their DS-map positions are relocated.
Raw legacy UTE is preserved independently; no cache generation/invalidation or
runtime reachability of historical room branches is assumed.
"""
from dataclasses import dataclass
from hashlib import sha256
from types import MappingProxyType
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, NativePackageContext, FormatError
from .preformat_pair import PreformatMarkerPair, SUFFIX, PATH
from .preformat_literals import PreformatLiterals
from .preformat_markers import parse as parse_markers, verify, relocate
from .native_literal_views import NativeUteLiterals, NativeTableLiterals, NativeLinkedTableLiterals
from .native_dialogue_choices import RawDialogueChoices, CachedDialogueChoices
from .native_safety import configuration, mapping, same
from .scene_pair import SCENE_PATH, links_from_scenes
from .scene_table import header, split
from .japanese_pair import aliases

ID = 'vn_gamemaker_red_strings:native-localization-group'
VARIANT = 'red-strings-native-tables-ute-preformat-markers-closure-v1'
LIMIT = 16 * 1024**2
AGGREGATE = 32 * 1024**2


def fail(code, message):
    raise GameAssetError(code, message)


@dataclass(frozen=True)
class Snapshot:
    files: tuple
    views: tuple
    locale_pair: tuple


class NativeTextGroup(PreformatMarkerPair):
    codec_id = ID
    variant = VARIANT
    raw_format_type = NativeUteLiterals
    cached_format_type = PreformatLiterals

    @classmethod
    def config(cls, config):
        try:
            value = configuration(config)
        except ValueError as error:
            raise GameAssetError('config', 'Unstable native localization configuration') from error
        if set(value) != {'variant', 'source_locale'} or value['variant'] != cls.variant or value['source_locale'] not in SUFFIX:
            fail('config', 'Select the exact native localization group and locale')
        return value

    def validate_context(self, config, *, context):
        value = self.config(config)
        if type(context) is not NativePackageContext or context.source_locale != value['source_locale']:
            fail('context', 'Native localization folder must match the project source locale')

    def read(self, stream):
        try:
            stream.seek(0, 2); size = stream.tell()
            if type(size) is not int or not 1 <= size <= LIMIT:
                fail('limit', 'Native localization member exceeds16MiB')
            stream.seek(0); parts = []
            for at in range(0, size, 65536):
                self.check(); block = stream.read(min(65536, size - at))
                if type(block) is not bytes or len(block) != min(65536, size - at):
                    fail('stream', 'Truncated native localization member')
                parts.append(block)
            if stream.read(1) != b'':
                fail('conflict', 'Native localization member grew during capture')
            return b''.join(parts)
        except (AttributeError, OSError, TypeError, ValueError) as error:
            if isinstance(error, GameAssetError):
                raise
            raise GameAssetError('stream', 'Cannot capture native localization member') from error

    def material(self, sources, config, context):
        value = self.config(config); self.validate_context(value, context=context)
        try:
            streams = mapping(sources, 320)
        except ValueError as error:
            raise GameAssetError('sources', 'Unstable native localization sources') from error
        suffix = SUFFIX[value['source_locale']]
        tables = {f'lang_{suffix}.ini', f'lang_extra_{suffix}.ini'}
        scenes = {n for n in streams if SCENE_PATH.fullmatch(n)}
        cached = {n for n in streams if PATH.fullmatch(n) and n.startswith(f'text_{suffix}/')}
        markers = {n.removesuffix('.preformat') + '_markers.ini' for n in cached}
        if (len(streams) != 320 or len(scenes) != 118 or len(cached) != 100
                or set(streams) != tables | scenes | cached | markers
                or any(n.removeprefix(f'text_{suffix}/').removesuffix('.preformat') not in scenes for n in cached)):
            fail('sources', 'Supply the two tables,118 original scenes and100 native cached/marker pairs')
        native_streams = list(streams.values())
        if any(aliases(a, b) for i, a in enumerate(native_streams) for b in native_streams[i + 1:]):
            fail('stream', 'Native localization sources must be independent')
        originals = {}; total = 0
        for name in sorted(streams):
            raw = self.read(streams[name]); total += len(raw)
            if total > AGGREGATE:
                fail('limit', 'Native localization closure exceeds32MiB')
            originals[name] = raw
        views = {}
        try:
            # The native loader removes line comments before interpreting tags.
            # Do not treat a commented-out VAR/percent pair as actor evidence.
            links = links_from_scenes(b'\n'.join(line.split(b'//', 1)[0] for line in originals[n].splitlines())
                                     for n in sorted(scenes))
            table_codec = NativeTableLiterals(); raw_codec = self.raw_format_type()
            for name in sorted(tables):
                doc = table_codec.parse(originals[name], {'variant': table_codec.variant})
                rows = {u.key.split('/', 1)[0] for u in doc.units}
                views[name] = header({k: v for k, v in links.items() if k in rows}) + originals[name]
            for name in sorted(scenes):
                doc = raw_codec.parse(originals[name], {'variant': raw_codec.variant})
                if doc.units:
                    views[name] = originals[name]
            for name in sorted(cached):
                cached_codec = self.cached_format_type()
                cached_codec.parse(originals[name], {'variant': getattr(cached_codec,'variant','red-strings-preformat-native-literal-runs-v1')})
                verify(originals[name], parse_markers(originals[name.removesuffix('.preformat') + '_markers.ini']))
                views[name] = originals[name]
        except FormatError as error:
            raise GameAssetError(error.diagnostic.code, 'Unsupported native localization structure') from error
        facts = tuple((n, len(raw), sha256(raw).digest()) for n, raw in originals.items())
        projected = tuple((n, len(raw), sha256(raw).digest()) for n, raw in sorted(views.items()))
        index = ArchiveIndex(self.codec_id, tuple(ArchiveMember(n, n, len(views[n])) for n in sorted(views)),
                             Snapshot(facts, projected, (context.source_locale, context.target_locale)))
        return streams, originals, views, index, value

    def inspect(self, sources, config, *, context):
        streams, originals, _, index, _ = self.material(sources, config, context)
        self.close_sources(streams, originals)
        return index

    def checked(self, sources, index, config, context):
        streams, originals, views, fresh, value = self.material(sources, config, context)
        if (not same(index, fresh) or type(index._members_by_key) is not MappingProxyType
                or set(index._members_by_key) != set(views)
                or any(index._members_by_key[m.key] is not m for m in index.members)):
            fail('snapshot', 'Native localization snapshot changed')
        return streams, originals, views, value, fresh

    def close_index(self, index, baseline):
        if (not same(index, baseline) or type(index._members_by_key) is not MappingProxyType
                or set(index._members_by_key) != {m.key for m in baseline.members}
                or any(index._members_by_key[m.key] is not m for m in index.members)):
            fail('snapshot', 'Native localization snapshot changed during caller callbacks')

    def read_member(self, sources, index, key, output, config, *, context):
        streams, originals, views, _, baseline = self.checked(sources, index, config, context)
        if type(key) is not str or key not in views or any(aliases(output, s) for s in streams.values()):
            fail('stream', 'Unknown or aliased native localization output')
        self.write(output, views[key]); self.close_sources(streams, originals)
        self.close_index(index, baseline)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        streams, originals, views, _, baseline = self.checked(sources, index, config, context)
        if (type(keys) is not tuple or any(type(k) is not str or k not in views for k in keys)
                or len(set(keys)) != len(keys) or not callable(open_output)):
            fail('contract', 'Expected unique ordered native localization keys')
        for key in keys:
            with open_output(key) as output:
                if any(aliases(output, s) for s in streams.values()):
                    fail('stream', 'Aliased native localization batch output')
                self.write(output, views[key])
        self.close_sources(streams, originals)
        self.close_index(index, baseline)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        streams, originals, views, value, baseline = self.checked(sources, index, config, context)
        try:
            targets, sinks = mapping(replacements, len(views)), mapping(outputs, 320)
        except ValueError as error:
            raise GameAssetError('mapping', 'Unstable localization targets/outputs') from error
        if set(targets) - set(views) or set(sinks) != set(streams):
            fail('sources', 'Native localization rebuild requires its exact output closure')
        all_streams = [*streams.values(), *targets.values(), *sinks.values()]
        if any(aliases(a, b) for i, a in enumerate(all_streams) for b in all_streams[i + 1:]):
            fail('stream', 'Native localization inputs/targets/outputs must be independent')
        for sink in sinks.values():
            sink.seek(0, 2)
            if sink.tell() != 0:
                fail('stream', 'Native localization outputs must initially be empty')
        result = dict(originals)
        for name, stream in targets.items():
            candidate = self.read(stream)
            if self.read(stream) != candidate:
                fail('conflict', 'Native localization replacement changed')
            codec = NativeLinkedTableLiterals() if name.startswith('lang_') else self.raw_format_type() if name.endswith('.ute') else self.cached_format_type()
            try:
                cfg = {'variant': codec.variant} if hasattr(codec, 'variant') else {'variant': 'red-strings-preformat-native-literal-runs-v1'}
                before, after = codec.parse(views[name], cfg), codec.parse(candidate, cfg)
                # Render through the strict original document rather than trusting
                # an externally supplied native file with altered instructions.
                if tuple(u.key for u in before.units) != tuple(u.key for u in after.units):
                    fail('metadata', 'Native localization replacement changed literal identities')
                verified = codec.render(before, {u.key: u.source for u in after.units}, cfg)
                if verified != candidate:
                    fail('metadata', 'Native localization replacement changed opaque structure')
                if name.startswith('lang_'):
                    result[name] = split(candidate)[2]
                else:
                    result[name] = candidate
                    if name.endswith('.preformat'):
                        marker = name.removesuffix('.preformat') + '_markers.ini'
                        result[marker] = relocate(originals[name], candidate, originals[marker])
            except FormatError as error:
                raise GameAssetError(error.diagnostic.code, 'Invalid native localization replacement') from error
        self.close_sources(streams, originals)
        self.close_index(index, baseline)
        self.validate_context(value, context=context)
        for name, sink in sinks.items():
            self.write(sink, result[name])
        self.close_sources(streams, originals)
        self.close_index(index, baseline)


class NativeDialogueChoiceGroup(NativeTextGroup):
    codec_id = 'vn_gamemaker_red_strings:native-dialogue-choice-localization-group'
    variant = 'red-strings-native-tables-raw-cached-choices-markers-closure-v1'
    raw_format_type = RawDialogueChoices
    cached_format_type = CachedDialogueChoices
