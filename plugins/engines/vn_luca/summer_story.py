# SPDX-License-Identifier: GPL-3.0-only
"""Source-pinned Summer Pockets attribution with same-length native editing."""
from collections.abc import Mapping
from dataclasses import replace
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from struct import Struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError, NativePackageContext
from .archive import HASH_VARIANT, LucaPakCodec, _aliases, _empty_output, _fail, _length, _write
from .checksum import XXH64
from .loopers_dialogue import MESSAGE, records
from .loopers_story import FILES, PARAM, SCRIPT, LoopersStory
from .script import MAX_BYTES, LucaScript, VARIANT as FIXED, _same


ID = 'vn_luca:summer-rb-english-speakers'
PACKAGE = 'vn_luca:summer-rb-linked-story'
PLAIN = {'variant': FIXED, 'language': 'en'}
CONFIG = {'variant': 'summer-rb-1.4.2.1-linked-en'}
ARCHIVE = {'variant': HASH_VARIANT, 'name_encoding': 'utf-8'}
MAGIC = b'SN-SUMMERRB-1421\0'
VOICE_SHA256 = '85fdfa6225eedb84a53a62d93c35d61c5a1050a94fb002bb9659c0a9efe179fe'
VOICE_SIZE = 311133
PREFIX_SIZE = len(MAGIC) + VOICE_SIZE
U16, U32, PAIR = Struct('<H'), Struct('<I'), Struct('<II')
SPECIAL = {'_build_time', '_varnum', '_varname', '_varstrname', '_scr_label', '_task'}


@lru_cache(maxsize=2)
def atlas(metadata):
    if (type(metadata) is not bytes or len(metadata) != VOICE_SIZE
            or sha256(metadata).hexdigest() != VOICE_SHA256
            or PAIR.unpack_from(metadata) != (18, 3)):
        raise FormatError('variant', 'Summer Pockets source voice metadata differs from the qualified original')
    names, pos = [], PAIR.size
    for _ in range(18):
        group = []
        for _ in range(3):
            end = metadata.index(b'\0', pos, pos + 240)
            group.append(metadata[pos:end].decode('utf8', 'strict'))
            pos = end + 1
        names.append(group[1])
    ranges = []
    for expected in ((1, 43859), (55001, 35)):
        start, count = PAIR.unpack_from(metadata, pos)
        if (start, count) != expected:
            raise FormatError('variant', 'Summer Pockets source voice ID range changed')
        pos += PAIR.size + count
        length, = U32.unpack_from(metadata, pos)
        if length != count * U32.size:
            raise FormatError('variant', 'Summer Pockets source voice mask extent changed')
        pos += U32.size
        masks = tuple(names[mask.bit_length() - 1] if 0 < mask < 1 << len(names) and mask.bit_count() == 1 else None
                      for mask, in U32.iter_unpack(metadata[pos:pos + length]))
        ranges.append((start, masks))
        pos += length + U32.size + count * U16.size
    return tuple(ranges)


def validate(config):
    if not isinstance(config, Mapping) or dict(config) != CONFIG:
        _fail('config', 'Select the exact English Summer Pockets linked scenario variant')


class SummerDialogue:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    def __init__(self):
        self.native = LucaScript()

    def validate_config(self, config):
        validate(config)

    def parse(self, raw, config):
        validate(config)
        if type(raw) is not bytes or not PREFIX_SIZE + 4 <= len(raw) <= PREFIX_SIZE + MAX_BYTES or not raw.startswith(MAGIC):
            raise FormatError('variant', 'Summer Pockets requires its native script and local voice projection')
        roster = atlas(raw[len(MAGIC):PREFIX_SIZE])
        native = raw[PREFIX_SIZE:]
        original = self.native.parse(native, PLAIN)
        commands = records(native)
        units = []
        for unit in original.units:
            row = commands[unit.order]
            if row.opcode == MESSAGE:
                voice, = U16.unpack_from(native, row.params)
                for first, names in roster:
                    if first <= voice < first + len(names) and (name := names[voice - first]):
                        unit = replace(unit, speaker=name)
                        break
            units.append(unit)
        return replace(original, format_id=self.format_id, raw=raw, units=tuple(units))

    def render(self, document, translations, config):
        if not _same(document, self.parse(document.raw, config)):
            raise FormatError('snapshot', 'Summer Pockets requires its original linked scene projection')
        old = self.native.parse(document.raw[PREFIX_SIZE:], PLAIN)
        return document.raw[:PREFIX_SIZE] + self.native.render(old, translations, PLAIN)


class SummerStory(LoopersStory):
    codec_id = PACKAGE
    version = '1.0.0'

    def __init__(self):
        self.archive = LucaPakCodec()
        self.dialogue = SummerDialogue()

    def validate_config(self, config):
        validate(config)

    def validate_context(self, config, *, context):
        validate(config)
        if type(context) is not NativePackageContext or context.source_locale != 'en':
            _fail('context', 'The linked Summer Pockets scenario requires English source locale')

    def snapshot(self, sources, config, context):
        self.validate_context(config, context=context)
        if (not isinstance(sources, Mapping) or set(sources) != FILES
                or _length(sources[SCRIPT]) > 32 * 1024**2 or _length(sources[PARAM]) > 4 * 1024**2):
            _fail('sources', 'Summer Pockets requires the two bounded original scenario and voice metadata files')
        script, param = sources[SCRIPT], sources[PARAM]
        index = self.archive.inspect(script, ARCHIVE)
        params = self.archive.inspect(param, ARCHIVE)
        scenes = {row.key: row for row in index.members if row.name not in SPECIAL}
        voice = next((row for row in params.members if row.name == '_voice_param'), None)
        if len(scenes) != 421 or len(index.members) != 427 or voice is None or voice.size != VOICE_SIZE:
            _fail('variant', 'Summer Pockets source carrier members differ from the qualified edition')
        buf = BytesIO()
        self.archive.read_member(param, params, voice.key, buf, ARCHIVE)
        voice_raw = buf.getvalue()
        atlas(voice_raw)
        members = tuple(ArchiveMember(row.key, row.name, row.size + PREFIX_SIZE) for row in scenes.values())
        hashes = tuple(sha256(self.archive._read(sources[name], 0, _length(sources[name]))).digest()
                       for name in (SCRIPT, PARAM))
        return ArchiveIndex(self.codec_id, members, hashes), index, scenes, voice_raw, None, None

    def read_members(self, sources, index, keys, open_output, config, *, context):
        archive, scenes, roster, _, _ = self.checked(sources, index, config, context)
        if type(keys) is not tuple or len(set(keys)) != len(keys) or set(keys) - scenes.keys():
            _fail('members', 'Summer Pockets requires distinct qualified scenario keys')
        for key in keys:
            row = scenes[key]
            raw = self._read(sources[SCRIPT], row)
            checksum = XXH64()
            checksum.update(raw)
            self.archive._verify_checksum(archive, row, checksum)
            with open_output(key) as output:
                _empty_output(sources[SCRIPT], output)
                _write(output, MAGIC + roster)
                for chunk in self.archive._blocks(BytesIO(raw), 0, len(raw)):
                    _write(output, chunk)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        archive, scenes, roster, _, _ = self.checked(sources, index, config, context)
        if (not isinstance(replacements, Mapping) or set(replacements) - scenes.keys()
                or not isinstance(outputs, Mapping) or set(outputs) != FILES):
            _fail('sources', 'Summer Pockets export requires known scenes and two native outputs')
        streams = (*sources.values(), *outputs.values(), *replacements.values())
        if any(_aliases(left, right) for i, left in enumerate(streams) for right in streams[i + 1:]):
            _fail('stream', 'Summer Pockets export requires independent streams')
        updates = {}
        prefix = MAGIC + roster
        for key, stream in replacements.items():
            row = scenes[key]
            if _length(stream) != row.size + PREFIX_SIZE:
                _fail('bounds', 'Summer Pockets scenario edits must retain their native size')
            old = prefix + self._read(sources[SCRIPT], row)
            edited = self.archive._read(stream, 0, _length(stream))
            try:
                before, after = self.dialogue.parse(old, config), self.dialogue.parse(edited, config)
                changes = {a.key: b.source for a, b in zip(before.units, after.units, strict=True) if a.source != b.source}
                if self.dialogue.render(before, changes, config) != edited:
                    _fail('variant', 'Summer Pockets edits may change qualified text fields only')
            except (FormatError, ValueError) as error:
                raise GameAssetError('variant', 'Summer Pockets edited scenario failed fixed-width validation') from error
            if edited != old:
                updates[key] = BytesIO(edited[PREFIX_SIZE:])
        param_size = _length(sources[PARAM])
        unchanged = self.archive._read(sources[PARAM], 0, param_size)
        if sha256(unchanged).digest() != index.state[1]:
            _fail('conflict', 'Summer Pockets voice carrier changed while exporting')
        _empty_output(sources[PARAM], outputs[PARAM])
        for chunk in self.archive._blocks(BytesIO(unchanged), 0, param_size):
            _write(outputs[PARAM], chunk)
        self.archive.rebuild(sources[SCRIPT], archive, updates, outputs[SCRIPT], ARCHIVE)
