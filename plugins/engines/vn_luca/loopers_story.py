"""Projection of native LOOPERS story PAK and its read-only voice roster.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import re

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError, NativePackageContext

from .archive import _aliases, _empty_output, _fail, _length, _write
from .cz import CzImageCodec
from .loopers_dialogue import (LoopersDialogue, VARIANT as FORMAT, MAX_VOICE_BYTES,
                               U32, project, records, unpack, voice_roster)
from .loopers_pak import LoopersPak, TEXT_CONFIG
from .script import MAX_BYTES, _read_string

ID = 'vn_luca:loopers-story'
VARIANT = 'loopers-story-and-voice-map-v1'
SCRIPT = 'files/SCRIPT.PAK'
PARAM = 'files/PARAM.PAK'
FILES = {SCRIPT, PARAM}
BOOKMARK = re.compile(rb'([A-Za-z0-9_]{1,32}):([0-9]{1,9}),')
MAX_BOOKMARK_BYTES = 256 * 1024
SCENE = re.compile(r'LOOPERS_scenario_([0-9]{2})')


def bookmarks(raw):
    if type(raw) is not bytes or not raw.startswith(b'LZW\0') or not 20 <= len(raw) <= MAX_BOOKMARK_BYTES:
        _fail('variant', 'LOOPERS bookmark table requires its plain compressed representation')
    size, = U32.unpack_from(raw, 4)
    if not 1 <= size <= MAX_BOOKMARK_BYTES:
        _fail('bounds', 'LOOPERS bookmark text exceeds its byte budget')
    return CzImageCodec()._expand(raw[8:], size).split(b'\r\n')


def relocate_bookmarks(line, shifts):
    parts = []
    at = 0
    for match in BOOKMARK.finditer(line):
        if match.start() != at:
            _fail('variant', 'LOOPERS bookmark list contains an unknown field')
        old = int(match[2])
        if old not in shifts:
            _fail('branch', 'LOOPERS bookmark does not target a native command boundary')
        parts.append(match[0] if shifts[old] == old else match[1] + b':' + str(shifts[old]).encode('ascii') + b',')
        at = match.end()
    if at != len(line):
        _fail('variant', 'LOOPERS bookmark list has an unqualified tail')
    return b''.join(parts)


class LoopersStory:
    api_version = 2
    batch_read_api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            _fail('config', 'Select the explicit Windows LOOPERS story package')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale != 'en':
            _fail('context', 'LOOPERS native story requires English as the source locale')

    def _read(self, stream, member):
        return self.archive._read(stream, member.state.offset, member.size)

    def __init__(self):
        self.archive = LoopersPak()

    def snapshot(self, sources, config, context):
        self.validate_context(config, context=context)
        if not isinstance(sources, Mapping) or set(sources) != FILES:
            _fail('sources', 'LOOPERS requires the original scenario and parameter archives')
        script, param = sources[SCRIPT], sources[PARAM]
        if _length(script) > 16 * 1024 * 1024 or _length(param) > 4 * 1024 * 1024:
            _fail('bounds', 'LOOPERS story package exceeds its source size budget')
        script_index = self.archive.inspect(script, TEXT_CONFIG)
        param_index = self.archive.inspect(param, TEXT_CONFIG)
        by_name = {m.name: m for m in script_index.members}
        voice = next((row for row in param_index.members if row.name == '_voice_param'), None)
        markers = by_name.get('_scr_label')
        if voice is None or markers is None or voice.size > MAX_VOICE_BYTES or markers.size > MAX_BOOKMARK_BYTES:
            _fail('variant', 'LOOPERS original voice or bookmark member is missing')
        metadata = self._read(param, voice)
        try:
            voice_roster(metadata)
        except FormatError as error:
            raise GameAssetError('variant', 'LOOPERS native attribution table could not be verified') from error
        labels = bookmarks(self._read(script, markers))
        scenes = {}
        for name, row in by_name.items():
            match = SCENE.fullmatch(name)
            if match:
                scene = int(match[1])
                if scene != row.state.native_id or scene >= len(labels) or row.size > MAX_BYTES:
                    _fail('variant', 'LOOPERS chapter does not match its native bookmark index')
                try:
                    starts = {r.offset: r.offset for r in records(self._read(script, row))}
                except FormatError as error:
                    raise GameAssetError('variant', 'LOOPERS native chapter could not be verified') from error
                relocate_bookmarks(labels[scene], starts)
                scenes[row.key] = row
        if sorted(r.state.native_id for r in scenes.values()) != list(range(1, 18)):
            _fail('variant', 'Expected all 17 native LOOPERS English story scenes')
        for key in ('シナリオフロー', 'test'):
            row = by_name.get(key)
            if row is None or row.size > MAX_BYTES:
                _fail('variant', 'LOOPERS cross-chapter scenario entry points are unavailable')
            raw = self._read(script, row)
            try:
                for record in records(raw):
                    if record.opcode in (21, 22):
                        end, data = _read_string(raw, record.params + (2 if record.opcode == 22 else 0),
                                                 record.stop, 'utf-8', 'filename')
                        if SCENE.fullmatch(data[-1]) and (record.stop - end not in (0, 4)
                                                       or any(raw[end:record.stop])):
                            _fail('branch', 'LOOPERS external chapter calls must enter at offset zero')
            except FormatError as error:
                raise GameAssetError('variant', 'LOOPERS chapter entry could not be verified') from error
        members = tuple(ArchiveMember(row.key, row.name, len(project(b'', metadata)) + row.size)
                        for row in scenes.values())
        signatures = tuple(sha256(self.archive._read(sources[key], 0, _length(sources[key]))).digest()
                           for key in (SCRIPT, PARAM))
        return ArchiveIndex(ID, members, signatures), script_index, scenes, metadata, markers, labels

    def inspect(self, sources, config, *, context):
        return self.snapshot(sources, config, context)[0]

    def checked(self, sources, index, config, context):
        fresh, archive, scenes, metadata, markers, labels = self.snapshot(sources, config, context)
        if type(index) is not ArchiveIndex or fresh != index or fresh.state != index.state:
            _fail('conflict', 'LOOPERS native story changed after inspection')
        return archive, scenes, metadata, markers, labels

    def read_member(self, sources, index, key, output, config, *, context):
        @contextmanager
        def target(_key):
            yield output
        self.read_members(sources, index, (key,), target, config, context=context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        _, scenes, metadata, _, _ = self.checked(sources, index, config, context)
        if (type(keys) is not tuple or len(keys) > len(scenes) or len(set(keys)) != len(keys)
                or set(keys) - set(scenes)):
            _fail('members', 'LOOPERS story needs known distinct scene keys')
        for key in keys:
            with open_output(key) as output:
                _empty_output(sources[SCRIPT], output)
                data = project(self._read(sources[SCRIPT], scenes[key]), metadata)
                for chunk in self.archive._blocks(BytesIO(data), 0, len(data)):
                    _write(output, chunk)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        archive, scenes, metadata, marker, original_labels = self.checked(sources, index, config, context)
        if (not isinstance(replacements, Mapping) or set(replacements) - set(scenes)
                or not isinstance(outputs, Mapping) or set(outputs) != FILES):
            _fail('sources', 'LOOPERS export requires known chapters and both original output files')
        streams = [*sources.values(), *outputs.values(), *replacements.values()]
        if any(_aliases(a, b) for i, a in enumerate(streams) for b in streams[i + 1:]):
            _fail('stream', 'LOOPERS inputs and outputs must be distinct streams')
        labels, native = list(original_labels), {}
        codec, fmt = LoopersDialogue(), {'variant': FORMAT}
        for key, stream in replacements.items():
            if not 1 <= _length(stream) <= MAX_BYTES + MAX_VOICE_BYTES:
                _fail('bounds', 'LOOPERS replacement exceeds its native document budget')
            old = self._read(sources[SCRIPT], scenes[key])
            edited = self.archive._read(stream, 0, _length(stream))
            try:
                original = codec.parse(project(old, metadata), fmt)
                fresh = codec.parse(edited, fmt)
                translations = {new.key: new.source for new, before in zip(fresh.units, original.units, strict=True)
                                if new.source != before.source}
                if codec.render(original, translations, fmt) != edited:
                    _fail('variant', 'LOOPERS replacement differs outside permitted translated message fields')
                _, changed, _ = unpack(edited)
                pairs = zip(original.state[0], fresh.state[0], strict=True)
                shifts = {left.offset: right.offset for left, right in pairs}
            except (FormatError, ValueError) as error:
                raise GameAssetError('variant', 'LOOPERS replacement chapter could not be verified') from error
            ordinal = scenes[key].state.native_id
            labels[ordinal] = relocate_bookmarks(labels[ordinal], shifts)
            if changed != old:
                native[key] = BytesIO(changed)
        if labels != original_labels:
            raw = b'\r\n'.join(labels)
            native[marker.key] = BytesIO(b'LZW\0' + U32.pack(len(raw)) + CzImageCodec()._pack(raw))
        _empty_output(sources[PARAM], outputs[PARAM])
        for chunk in self.archive._blocks(sources[PARAM], 0, _length(sources[PARAM])):
            _write(outputs[PARAM], chunk)
        self.archive.rebuild(sources[SCRIPT], archive, native, outputs[SCRIPT], TEXT_CONFIG)
