# SPDX-License-Identifier: GPL-3.0-only
"""Project ordinary scene speaker tags without executing GameMaker commands."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import re

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, native_context_to_dict

from .japanese_pair import EN_NAMES, KEYS, JapanesePair, aliases, fail, mapping
from .scene_table import SceneTable, CONFIG as VIEW, TABLE_CONFIG, header, split

SCENE_PATH = re.compile(r'(?:Club|Intro|Ltd|Supercontinent|Zen)/(?:[A-Za-z0-9_-]+/)?[A-Za-z0-9_.-]+\.ute\Z')
REFERENCE = re.compile(r'%([A-Za-z0-9_.-]{1,120})%')
TAGGED = re.compile(r'\[VAR:NF_([A-Za-z0-9_]{1,40})\]%([A-Za-z0-9_.-]{1,120})%')
MAX_SCENES = 256
MAX_SCENE_BYTES = 512 * 1024
MAX_AGGREGATE = 8 * 1024**2


@dataclass(frozen=True)
class Snapshot:
    files: tuple
    views: tuple
    context: tuple


def links_from_scenes(scenes):
    counts = Counter()
    links = {}
    for scene in scenes:
        try:
            text = scene.decode('utf-8-sig', 'strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'Expected strict UTF-8 plain scene files') from error
        if '\0' in text:
            raise FormatError('encoding', 'Scene source contains binary controls')
        counts.update(REFERENCE.findall(text))
        for speaker, key in TAGGED.findall(text):
            links[key] = speaker
    return {key: speaker for key, speaker in links.items() if counts[key] == 1}


class LinkedTablePair(JapanesePair):

    def inputs(self, sources, config, context):
        self.validate_context(config, context=context)
        streams = mapping(sources, MAX_SCENES + 2)
        scenes = sorted(set(streams) - set(self.names))
        if (not set(self.names) <= set(streams) or not scenes
                or any(SCENE_PATH.fullmatch(name) is None for name in scenes)):
            fail('sources', 'Provide both native tables and explicit plain scene files')
        if len({id(stream) for stream in streams.values()}) != len(streams):
            fail('sources', 'Scene evidence streams must be distinct')
        return streams

    def material(self, streams, context):
        language = native_context_to_dict(context)
        names = sorted(streams)
        originals = {}
        total = 0
        for name in names:
            raw = self.read(streams[name])
            if not raw or (name not in self.names and len(raw) > MAX_SCENE_BYTES):
                fail('limit', 'Missing or oversized local scene input')
            total += len(raw)
            if total > MAX_AGGREGATE:
                fail('limit', 'Scene evidence exceeds its aggregate bound')
            originals[name] = raw
        adapter = SceneTable(self.cancellation)
        views = []
        try:
            links = links_from_scenes(originals[name] for name in names if name not in self.names)
            for name in self.names:
                doc = adapter.table.parse(originals[name], TABLE_CONFIG)
                selected = {u.key: links[u.key] for u in doc.units if u.key in links}
                views.append(header(selected) + originals[name])
        except FormatError as error:
            fail(error.diagnostic.code, 'Local scene evidence or table structure is unsupported')
        state = Snapshot(tuple((name, sha256(originals[name]).digest()) for name in names),
                         tuple((len(view), sha256(view).digest()) for view in views),
                         (language['source_locale'], language['target_locale']))
        members = tuple(ArchiveMember(key, name, len(view)) for key, name, view in zip(KEYS, self.names, views, strict=True))
        if language != native_context_to_dict(context):
            fail('context', 'Scene language context changed')
        return ArchiveIndex(self.codec_id, members, state), originals, tuple(views)

    def inspect(self, sources, config, *, context):
        streams = self.inputs(sources, config, context)
        index, originals, _ = self.material(streams, context)
        self.check_sources(streams, originals)
        return index

    def compare(self, streams, index, context):
        fresh, originals, views = self.material(streams, context)
        if (type(index) is not ArchiveIndex or index != fresh or type(index.state) is not Snapshot
                or index.state != fresh.state or any(member.state is not None for member in index.members)):
            fail('conflict', 'Scene-linked table input or member metadata changed')
        return originals, views

    def check_sources(self, streams, originals):
        if any(self.read(streams[name]) != raw for name, raw in originals.items()):
            fail('conflict', 'A native table or scene source changed')

    def read_member(self, sources, index, member_key, output, config, *, context):
        streams = self.inputs(sources, config, context)
        originals, views = self.compare(streams, index, context)
        if type(member_key) is not str or member_key not in KEYS:
            fail('unknown_member', 'Unknown scene-linked language table')
        if any(aliases(output, stream) for stream in streams.values()):
            fail('stream', 'Scene view output aliases an input')
        self.output(output, views[KEYS.index(member_key)])
        self.check_sources(streams, originals)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        streams = self.inputs(sources, config, context)
        changes = mapping(replacements, 2)
        outputs = mapping(outputs, MAX_SCENES + 2)
        if set(changes) - set(KEYS) or set(outputs) != set(streams):
            fail('sources', 'Scene outputs must exactly match native inputs')
        all_streams = [*streams.values(), *outputs.values(), *changes.values()]
        if any(aliases(a, b) for i, a in enumerate(all_streams) for b in all_streams[i + 1:]):
            fail('stream', 'Scene native streams must be distinct')
        for output in outputs.values():
            self.empty(output)
        originals, views = self.compare(streams, index, context)
        result = dict(originals)
        adapter = SceneTable(self.cancellation)
        for key, stream in changes.items():
            position = KEYS.index(key)
            candidate = self.read(stream)
            if self.read(stream) != candidate:
                fail('conflict', 'Scene translation replacement changed')
            try:
                original = adapter.parse(views[position], VIEW)
                edited = adapter.parse(candidate, VIEW)
                if tuple((u.key, u.speaker) for u in original.units) != tuple((u.key, u.speaker) for u in edited.units):
                    fail('integrity', 'Scene translation changed speaker or key identities')
                replacements = {a.key: b.source for a, b in zip(original.units, edited.units, strict=True)
                                if a.source != b.source}
                if adapter.render(original, replacements, VIEW) != candidate:
                    fail('integrity', 'Scene translation changed opaque native bytes')
                result[self.names[position]] = split(candidate)[2]
            except FormatError as error:
                fail(error.diagnostic.code, 'Invalid native scene-linked table translation')
        self.check_sources(streams, originals)
        for name, output in outputs.items():
            self.output(output, result[name])
        self.check_sources(streams, originals)
        self.validate_context(config, context=context)


class LinkedEnglishPair(LinkedTablePair):
    codec_id = 'vn_gamemaker_red_strings:english-scene-pair'
    variant = 'en-percent-key-scene-linked-pair-v1'
    names = EN_NAMES
    source_locale = 'en'


class LinkedJapanesePair(LinkedTablePair):
    codec_id = 'vn_gamemaker_red_strings:japanese-scene-pair'
    variant = 'ja-percent-key-scene-linked-pair-v1'
