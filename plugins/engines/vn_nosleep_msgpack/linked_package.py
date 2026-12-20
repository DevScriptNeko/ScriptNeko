# SPDX-License-Identifier: GPL-3.0-only
"""Read-only native actor inputs linked to writable No Sleep text resources."""

from collections import defaultdict
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import os
import re
from threading import Lock

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError, NativePackageContext

from .binary import LIMIT
from .chara_metadata import actors, MAX_BYTES as META_LIMIT
from .linked_text import BASE, LinkedText, CONFIG as TEXT, MAX_DOC, projection, split
from .psync_code import speaker_links, MAX_WIRE

ID = 'vn_nosleep_msgpack:native-actors'
VARIANT = 'nosleep-psynca-v47-linked-local-text-v1'
GAME = 'NoSleepForKanameDate_Data/'
ASSETS = GAME + 'StreamingAssets/'
META = GAME + 'il2cpp_data/Metadata/global-metadata.dat'
CODE = ASSETS + 'AutoGen/Scripts/'
LOCALES = {'en': {'en'}, 'ja': {'ja'}, 'zh_CN': {'zh', 'zh-CN', 'zh-Hans'}, 'zh_TW': {'zh-TW', 'zh-Hant'}}
FILENAME = re.compile(r'[A-Za-z0-9_]{1,128}\Z')
CHUNK = 256 * 1024
MAX_FILES = 512


def fail(code, message):
    raise GameAssetError(code, message)


def length(stream):
    at = stream.tell()
    stream.seek(0, 2)
    size = stream.tell()
    stream.seek(at)
    return size


def identities(stream):
    keys = {('object', id(stream))}
    try:
        stat = os.fstat(stream.fileno())
        keys.add(('file', stat.st_dev, stat.st_ino))
    except (AttributeError, OSError, ValueError):
        pass
    return keys


def stream_set(streams, *, distinct=False):
    seen = set()
    for stream in streams:
        keys = identities(stream)
        if distinct and seen & keys:
            fail('stream', 'PsyncA native destinations must use independent files')
        seen.update(keys)
    return seen


def emit(stream, data):
    if length(stream):
        fail('stream', 'No Sleep destination must be empty')
    for at in range(0, len(data), CHUNK):
        block = data[at:at + CHUNK]
        if stream.write(block) != len(block):
            fail('stream', 'No Sleep destination rejected native bytes')


@dataclass(frozen=True)
class Binding:
    source: str


class LinkedPackage:
    text_config = TEXT
    api_version = 2
    codec_id = ID
    version = '1.0.0'
    can_write = True
    batch_read_api_version = 1

    def __init__(self, check=lambda: None):
        self.check = check
        self.format = LinkedText()
        self.lock = Lock()
        self.cache = None

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'language'}
                or config['variant'] != VARIANT or type(config['language']) is not str
                or config['language'] not in LOCALES):
            fail('config', 'Select an exact No Sleep native dialogue language')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale not in LOCALES[config['language']]:
            fail('context', 'No Sleep source locale does not match its exact local files')

    def read(self, stream, bound):
        size = length(stream)
        if not 0 < size <= bound:
            fail('limit', 'No Sleep physical source exceeds its bounded extent')
        stream.seek(0)
        chunks = []
        for at in range(0, size, CHUNK):
            self.check()
            expected = min(CHUNK, size - at)
            block = stream.read(expected)
            if type(block) is not bytes or len(block) != expected:
                fail('stream', 'No Sleep physical source was truncated')
            chunks.append(block)
        if length(stream) != size:
            fail('conflict', 'No Sleep physical source changed while reading')
        return b''.join(chunks)

    def roster(self, metadata, code, signature):
        with self.lock:
            if self.cache is not None and self.cache[0] == signature:
                return self.cache[1]
            names = actors(metadata)
            merged = defaultdict(set)
            for data in code:
                self.check()
                for key, ids in speaker_links(data, self.check).items():
                    merged[key].update(ids)
            chapters = defaultdict(dict)
            for (scene, key), ids in merged.items():
                if len(ids) == 1:
                    identity = next(iter(ids))
                    if identity not in names:
                        fail('layout', 'No Sleep talk call references an unknown native actor')
                    if identity > 2:
                        chapters[scene][key] = names[identity]
            self.cache = signature, chapters
            return chapters

    def snapshot(self, sources, config, context):
        self.validate_context(config, context=context)
        prefix = ASSETS + 'Text/' + config['language'] + '/'
        if not isinstance(sources, Mapping) or not 3 <= len(sources) <= MAX_FILES or META not in sources:
            fail('sources', 'No Sleep requires exact text, compiled scripts and local native metadata')
        data, text, code = {}, [], []
        for name in sorted(sources):
            if name == META:
                data[name] = self.read(sources[name], META_LIMIT)
            elif name.startswith(prefix) and FILENAME.fullmatch(name[len(prefix):]):
                data[name] = self.read(sources[name], LIMIT)
                text.append(name)
            elif (name.startswith(CODE) and name.endswith('.code')
                  and (FILENAME.fullmatch(name[len(CODE):-5]) or name == CODE + 'PsyncA.Common.code')):
                data[name] = self.read(sources[name], MAX_WIRE)
                code.append(name)
            else:
                fail('sources', 'No Sleep package contains an unqualified native path')
        if not text or not code:
            fail('sources', 'No Sleep requires both native text and actor inputs')
        signatures = {name: sha256(raw).digest() for name, raw in data.items()}
        actor_signature = (signatures[META], *(signatures[name] for name in code))
        roster = self.roster(data[META], (data[name] for name in code), actor_signature)
        members, projected = [], {}
        for ordinal, name in enumerate(text):
            self.check()
            scene = name[len(prefix):]
            original = data[name]
            try:
                doc = self.format.base.parse(original, BASE)
                named = roster.get(scene, {})
                labels = {key: named[key] for _, key in doc.state.entries if key in named}
                payload = projection(original, labels)
            except FormatError as error:
                raise GameAssetError('layout', 'No Sleep selected local text could not be linked') from error
            key = f'scene-{ordinal:03d}'
            members.append(ArchiveMember(key, scene, len(payload), state=Binding(name)))
            projected[key] = payload
        index = ArchiveIndex(ID, tuple(members), tuple(sorted(signatures.items())))
        return index, data, projected

    def inspect(self, sources, config, *, context):
        return self.snapshot(sources, config, context)[0]

    def current(self, sources, index, config, context):
        fresh, data, projected = self.snapshot(sources, config, context)
        if (type(index) is not ArchiveIndex or fresh != index or fresh.state != index.state
                or any(a.state != b.state for a, b in zip(fresh.members, index.members, strict=True))):
            fail('conflict', 'No Sleep native text or actor source changed after inspection')
        return fresh, data, projected

    def read_member(self, sources, index, key, output, config, *, context):
        @contextmanager
        def opened(_):
            yield output
        self.read_members(sources, index, (key,), opened, config, context=context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        _, _, projected = self.current(sources, index, config, context)
        if (type(keys) is not tuple or len(keys) > len(projected) or any(type(key) is not str for key in keys)
                or len(set(keys)) != len(keys) or set(keys) - projected.keys() or not callable(open_output)):
            fail('key', 'No Sleep actor-linked read requires known distinct scenes')
        source_ids = stream_set(sources.values())
        for key in keys:
            self.check()
            with open_output(key) as output:
                if identities(output) & source_ids:
                    fail('stream', 'PsyncA output aliases an original native source')
                emit(output, projected[key])

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        fresh, original, projected = self.current(sources, index, config, context)
        if (not isinstance(replacements, Mapping) or replacements.keys() - projected.keys()
                or not isinstance(outputs, Mapping) or set(outputs) != set(sources)):
            fail('sources', 'No Sleep export requires all native outputs and known text replacements')
        source_ids = stream_set(sources.values())
        output_ids = stream_set(outputs.values(), distinct=True)
        if source_ids & output_ids:
            fail('stream', 'PsyncA native output aliases an original file')
        reserved_ids = source_ids | output_ids
        edits = {}
        for key, stream in replacements.items():
            if identities(stream) & reserved_ids:
                fail('stream', 'PsyncA text replacement aliases an original or output file')
            edited = self.read(stream, MAX_DOC)
            try:
                before = self.format.parse(projected[key], self.text_config)
                after = self.format.parse(edited, self.text_config)
                targets = {a.key: b.source for a, b in zip(before.units, after.units, strict=True) if a.source != b.source}
                if self.format.render(before, targets, self.text_config) != edited:
                    fail('layout', 'No Sleep replacement changed native actor or other immutable fields')
                edits[fresh.member(key).state.source] = split(edited)[0]
            except (FormatError, ValueError) as error:
                raise GameAssetError('layout', 'No Sleep actor-linked replacement could not be verified') from error
        for name, output in outputs.items():
            self.check()
            emit(output, edits.get(name, original[name]))
