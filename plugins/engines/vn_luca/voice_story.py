"""Native LUCA scenario package with voice tables and inter-file relocation.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
import re

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError, NativePackageContext

from .archive import HASH_VARIANT, LucaPakCodec, _aliases, _empty_output, _fail, _length, _write
from .cz import CzImageCodec
from .loopers_dialogue import MAX_VOICE_BYTES, U32, project, records
from .loopers_story import LoopersStory, SCRIPT, PARAM, FILES, MAX_BOOKMARK_BYTES, bookmarks
from .script import MAX_BYTES
from .voice_dialogue import EDITIONS, LucaVoiceDialogue, cross_calls, split_project, voice_names

ID = 'vn_luca:voice-story'
VARIANT = 'luca-english-voice-story-v1'
ARCHIVE = {'variant': HASH_VARIANT, 'name_encoding': 'utf-8'}
BOOKMARK = re.compile(rb'([^\r\n,:()]{1,512}):([0-9]{1,9})\([0-9]{1,9}\),')


def update_bookmarks(line, offsets):
    output, at = [], 0
    for field in BOOKMARK.finditer(line):
        if field.start() != at:
            _fail('variant', 'LUCA bookmark list contains an unqualified entry')
        old = int(field[2])
        if old not in offsets:
            _fail('branch', 'LUCA bookmark references an absent native command')
        start, end = field.span(2)
        value = field[2] if offsets[old] == old else str(offsets[old]).encode('ascii')
        output.extend((line[at:start], value, line[end:field.end()]))
        at = field.end()
    if at != len(line):
        _fail('variant', 'LUCA bookmark list has an unqualified tail')
    return b''.join(output)


def rewrite_explicit_calls(raw, target_offsets, *, air=False):
    """Translate one immutable coordinate system into another."""
    result = None
    for operand, target, address in cross_calls(raw, records(raw, air=air)):
        if operand is None:
            continue
        mapping = target_offsets.get(target)
        if mapping is None:
            continue
        destination = mapping[address]
        if destination != address:
            if result is None:
                result = bytearray(raw)
            U32.pack_into(result, operand, destination)
    return bytes(result) if result is not None else raw


class LucaVoiceStory(LoopersStory):
    codec_id = ID
    variant = VARIANT
    source_locale = 'en'
    editions = EDITIONS

    def __init__(self):
        self.archive = LucaPakCodec()

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'edition', 'documents'}
                or config['variant'] != self.variant or type(config['edition']) is not str
                or config['edition'] not in self.editions):
            _fail('config', 'Select an explicit English LUCA linked scenario package')
        documents = config['documents']
        if (not isinstance(documents, (tuple, list)) or not 1 <= len(documents) <= 64
                or any(type(value) is not str or not 1 <= len(value) <= 120 for value in documents)
                or len(set(documents)) != len(documents)):
            _fail('config', 'LUCA package requires distinct qualified scenario member names')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale != self.source_locale:
            _fail('context', f'LUCA native story requires {self.source_locale} as the source locale')

    @staticmethod
    def project_name(name):
        return name

    def document_codec(self):
        return LucaVoiceDialogue()

    def snapshot(self, sources, config, context):
        self.validate_context(config, context=context)
        if not isinstance(sources, Mapping) or set(sources) != FILES:
            _fail('sources', 'LUCA story requires both native SCRIPT and PARAM files')
        script, param = sources[SCRIPT], sources[PARAM]
        if _length(script) > 16 * 1024 * 1024 or _length(param) > 4 * 1024 * 1024:
            _fail('bounds', 'LUCA linked story exceeds its native source byte budget')
        archive = self.archive.inspect(script, ARCHIVE)
        params = self.archive.inspect(param, ARCHIVE)
        by_name = {m.name: m for m in archive.members}
        marker = by_name.get('_scr_label')
        voice = next((m for m in params.members if m.name == '_voice_param'), None)
        if marker is None or voice is None or marker.size > MAX_BOOKMARK_BYTES or voice.size > MAX_VOICE_BYTES:
            _fail('variant', 'LUCA original voice or bookmark member is missing')
        voice_data = self._read(param, voice)
        try:
            voice_names(voice_data, config['edition'])
        except FormatError as error:
            raise GameAssetError('variant', 'LUCA original voice roster is invalid') from error
        labels = bookmarks(self._read(script, marker))
        wanted = set(config['documents'])
        if wanted - by_name.keys():
            _fail('variant', 'LUCA selected scenario member is missing')
        scenes = {m.key: m for m in archive.members if m.name in wanted}
        starts, calls = {}, []
        for row in archive.members:
            if row.name.startswith('_') and row.name not in wanted:
                continue
            if not 1 <= row.size <= MAX_BYTES:
                _fail('bounds', 'LUCA native scenario exceeds its member byte budget')
            raw = self._read(script, row)
            try:
                entries = records(raw, air=config['edition'] == 'air')
                offsets = {entry.offset: i for i, entry in enumerate(entries)}
                starts[row.name] = offsets
                calls.extend(cross_calls(raw, entries))
            except FormatError as error:
                raise GameAssetError('variant', 'LUCA external scenario references could not be verified') from error
            if row.name in wanted:
                native_id = row.state.native_id
                if native_id < len(labels):
                    update_bookmarks(labels[native_id], {offset: offset for offset in offsets})
                elif row.name != '_varstr':
                    _fail('branch', 'LUCA scenario has no corresponding native bookmark line')
        for _, target, offset in calls:
            if target not in starts or offset not in starts[target]:
                _fail('branch', 'LUCA external call references an absent original command')
        prefix_size = len(project(b'', voice_data))
        members = tuple(ArchiveMember(row.key, self.project_name(row.name), row.size + prefix_size)
                        for row in scenes.values())
        state = tuple(sha256(self.archive._read(sources[key], 0, _length(sources[key]))).digest()
                      for key in (SCRIPT, PARAM))
        return ArchiveIndex(self.codec_id, members, state), archive, scenes, voice_data, marker, (labels, starts)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        _, scenes, metadata, _, (_, starts) = self.checked(sources, index, config, context)
        if (type(keys) is not tuple or len(keys) > len(scenes) or len(set(keys)) != len(keys)
                or set(keys) - set(scenes)):
            _fail('members', 'LUCA story needs known distinct chapter keys')
        for key in keys:
            native = self._read(sources[SCRIPT], scenes[key])
            try:
                raw = project(rewrite_explicit_calls(native, starts, air=config['edition'] == 'air'), metadata)
            except (FormatError, KeyError) as error:
                raise GameAssetError('branch', 'LUCA external call cannot be projected') from error
            with open_output(key) as output:
                _empty_output(sources[SCRIPT], output)
                for chunk in self.archive._blocks(BytesIO(raw), 0, len(raw)):
                    _write(output, chunk)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        archive, scenes, metadata, marker, (original_labels, starts) = self.checked(sources, index, config, context)
        if (not isinstance(replacements, Mapping) or set(replacements) - set(scenes)
                or not isinstance(outputs, Mapping) or set(outputs) != FILES):
            _fail('sources', 'LUCA story export requires known native chapters and both output files')
        streams = [*sources.values(), *outputs.values(), *replacements.values()]
        if any(_aliases(a, b) for i, a in enumerate(streams) for b in streams[i + 1:]):
            _fail('stream', 'LUCA native source and replacement streams must be distinct')
        native, shifts, labels = {}, {}, list(original_labels)
        codec = self.document_codec()
        fmt = {'variant': codec.variant, 'edition': config['edition']}
        original_offsets = {name: {i: offset for offset, i in entries.items()} for name, entries in starts.items()}
        for key, replacement in replacements.items():
            length = _length(replacement)
            if not 1 <= length <= MAX_BYTES + MAX_VOICE_BYTES:
                _fail('bounds', 'LUCA translated scenario exceeds its native byte budget')
            old = self._read(sources[SCRIPT], scenes[key])
            edited = self.archive._read(replacement, 0, length)
            try:
                before = codec.parse(project(rewrite_explicit_calls(old, starts, air=config['edition'] == 'air'), metadata), fmt)
                after = codec.parse(edited, fmt)
                translations = {b.key: b.source for a, b in zip(before.units, after.units, strict=True)
                                if a.source != b.source}
                if codec.render(before, translations, fmt) != edited:
                    _fail('variant', 'LUCA replacement changed data outside permitted message fields')
                _, _, new = split_project(edited)
                new = rewrite_explicit_calls(new, original_offsets, air=config['edition'] == 'air')
                pairs = zip(before.state[0], after.state[0], strict=True)
                offsets = {a.offset: b.offset for a, b in pairs}
            except (FormatError, ValueError, KeyError) as error:
                raise GameAssetError('variant', 'LUCA replacement could not be verified') from error
            if new == old:
                continue
            row = scenes[key]
            shifts[row.name] = offsets
            native[key] = new
            if row.state.native_id < len(labels):
                labels[row.state.native_id] = update_bookmarks(labels[row.state.native_id], offsets)
        if shifts:
            for row in archive.members:
                if row.name.startswith('_') and row.key not in scenes:
                    continue
                raw = native.get(row.key)
                if raw is None:
                    raw = self._read(sources[SCRIPT], row)
                try:
                    patched = rewrite_explicit_calls(raw, shifts, air=config['edition'] == 'air')
                except (FormatError, KeyError) as error:
                    raise GameAssetError('branch', 'LUCA external call relocation could not be verified') from error
                if patched != raw:
                    native[row.key] = patched
        if labels != original_labels:
            table = b'\r\n'.join(labels)
            native[marker.key] = b'LZW\0' + U32.pack(len(table)) + CzImageCodec()._pack(table)
        _empty_output(sources[PARAM], outputs[PARAM])
        for chunk in self.archive._blocks(sources[PARAM], 0, _length(sources[PARAM])):
            _write(outputs[PARAM], chunk)
        self.archive.rebuild(sources[SCRIPT], archive, {k: BytesIO(v) for k, v in native.items()}, outputs[SCRIPT], ARCHIVE)
