# SPDX-License-Identifier: GPL-3.0-only
"""Local source metadata for the exact Zodiac Trial native script set."""
import ast
from collections import Counter
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import re
from struct import Struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Cancellation, Document, FormatError, GameAssetError
from .compiled import CompiledRpycLiterals, ZODIAC_START_VARIANT
from .compiled_ui import CompiledDisplayText
from .paired_source import (
    PROMPTS_VARIANT, PROMPT_SOURCES, PairedRpycSourceCodec, START_VARIANT, aliases, mapping,
)

PACKAGE = 'vn_renpy_container:zodiac-native-script-set'
FORMAT = 'vn_renpy_container:zodiac-native-speaker-rpyc'
VARIANT = 'zodiac-native-speakers-v1'
PROMPT_VARIANT = 'zodiac-native-speakers-and-prompts-v2'
PROMPT_MAGIC = b'SNZODI\x02'
SCRIPT = 'game/script.rpy'
PIN = '0ae42fdc6b0714a0cde26fbf683f591454128982a65918da370db1941b1b619e'
MAGIC = b'SNZODI\x01'
SIZE = Struct('<I')
DECLARATION = re.compile(r'^define\s+(\w+)\s*=\s*(Character\(.+)$')
LIMIT = 256 * 1024


def labels(raw):
    if not 0 < len(raw) <= LIMIT or sha256(raw).hexdigest() != PIN:
        raise FormatError('source_fingerprint', 'Expected original Zodiac Trial declarations')
    result = {}
    for line in raw.decode('utf-8-sig').splitlines():
        if not (match := DECLARATION.fullmatch(line)):
            continue
        alias, expression = match.groups()
        call = ast.parse(expression, mode='eval').body
        if not (alias not in result and isinstance(call, ast.Call) and call.args
                and isinstance(call.func, ast.Name) and call.func.id == 'Character'
                and isinstance(call.args[0], ast.Constant) and type(call.args[0].value) is str
                and 0 < len(call.args[0].value) <= 128
                and not any(word.arg in (None, 'dynamic', 'kind', 'name') for word in call.keywords)):
            raise FormatError('variant', 'Unsupported Zodiac Trial character declaration')
        result[alias] = call.args[0].value
    if len(result) != 35:
        raise FormatError('variant', 'Zodiac Trial character table count changed')
    duplicate = Counter(result.values())
    return {alias: label + ' [' + alias + ']' if duplicate[label] > 1 else label
            for alias, label in result.items()}


def split(raw, magic=MAGIC):
    if type(raw) is not bytes or not raw.startswith(magic) or len(raw) <= len(magic) + SIZE.size:
        raise FormatError('variant', 'Expected Zodiac Trial local source projection')
    length, = SIZE.unpack_from(raw, len(magic))
    start = len(magic) + SIZE.size
    end = start + length
    if not 0 < length <= LIMIT or end >= len(raw):
        raise FormatError('variant', 'Invalid Zodiac Trial source projection size')
    return raw[start:end], raw[end:]


class ZodiacNamedRpyc:
    api_version, format_id, version = 1, FORMAT, '1.0.0'

    def __init__(self, cancellation=None):
        self.parent = CompiledRpycLiterals(cancellation)
        self.prompts = CompiledDisplayText(cancellation)

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) not in ({'variant': VARIANT}, {'variant': PROMPT_VARIANT}):
            raise FormatError('config', 'Select the exact Zodiac Trial speaker projection')

    def projected(self, raw, config):
        is_prompt = config['variant'] == PROMPT_VARIANT
        definition, compiled = split(raw, PROMPT_MAGIC if is_prompt else MAGIC)
        names = labels(definition)
        adapter = self.prompts if is_prompt else self.parent
        native = adapter.parse(compiled, {'variant': ZODIAC_START_VARIANT})
        units = tuple(replace(unit, speaker=names[unit.speaker]) if unit.speaker else unit for unit in native.units)
        return adapter, native, Document(FORMAT, raw, units, native.state, native.diagnostics)

    def parse(self, raw, config):
        self.validate_config(config)
        return self.projected(raw, config)[2]

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or document.format_id != FORMAT:
            raise FormatError('snapshot', 'Expected original Zodiac Trial document')
        adapter, native, checked = self.projected(document.raw, config)
        if document != checked:
            raise FormatError('snapshot', 'Zodiac Trial speaker metadata differs from local source')
        return document.raw[:-len(native.raw)] + adapter.render(native, translations, {'variant': ZODIAC_START_VARIANT})

    def parse_with_cancellation(self, raw, config, cancellation):
        return type(self)(cancellation if callable(getattr(cancellation, 'check', None))
                          else Cancellation(cancellation)).parse(raw, config)

    def render_with_cancellation(self, document, translations, config, cancellation):
        return type(self)(cancellation if callable(getattr(cancellation, 'check', None))
                          else Cancellation(cancellation)).render(document, translations, config)


class ZodiacScriptSet:
    api_version, codec_id, version, can_write = 2, PACKAGE, '1.0.0', True

    def __init__(self, cancellation=None):
        self.pair = PairedRpycSourceCodec(cancellation)

    def config(self, config):
        values = mapping(config, 2)
        files = values.get('compiled_files')
        if (values.get('variant') not in (VARIANT, PROMPT_VARIANT) or type(files) not in (tuple, list) or len(files) != 23
                or any(type(file) is not str or not re.fullmatch(r'game/[a-z0-9]+\.rpyc', file) for file in files)
                or len(set(files)) != len(files) or SCRIPT+'c' not in files):
            raise GameAssetError('config', 'Select the exact Zodiac Trial loose script set')
        if values['variant'] == PROMPT_VARIANT and not PROMPT_SOURCES.issubset(files):
            raise GameAssetError('config', 'Missing source-bound Zodiac input prompt scripts')
        return tuple(files)

    def validate_config(self, config):
        self.config(config)

    def validate_context(self, config, *, context):
        files = self.config(config)
        self.pair.validate_context(self.pair_config(files[0], config), context=context)

    @staticmethod
    def pair_config(name, config):
        variant = PROMPTS_VARIANT if config['variant'] == PROMPT_VARIANT and name in PROMPT_SOURCES else START_VARIANT
        return {'variant': variant, 'compiled_file': name, 'source_file': name[:-1]}

    @classmethod
    def projection_magic(cls, name, config):
        return PROMPT_MAGIC if cls.pair_config(name, config)['variant'] == PROMPTS_VARIANT else MAGIC

    def inputs(self, sources, config, context):
        files = self.config(config)
        streams = mapping(sources, len(files) * 2)
        if set(streams) != {part for name in files for part in (name, name[:-1])}:
            raise GameAssetError('sources', 'Provide all original Zodiac Trial source pairs')
        raw = self.pair.read(streams[SCRIPT], LIMIT)
        if sha256(raw).hexdigest() != PIN:
            raise GameAssetError('source_fingerprint', 'Zodiac Trial declarations differ')
        return files, streams, raw

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        files, streams, raw = self.inputs(sources, config, context)
        pairs = tuple(self.pair.inspect({name: streams[name], name[:-1]: streams[name[:-1]]},
                     self.pair_config(name, config), context=context) for name in files)
        overhead = len(MAGIC) + SIZE.size + len(raw)
        members = tuple(ArchiveMember(name, name, pair.member('compiled').size + overhead)
                        for name, pair in zip(files, pairs, strict=True))
        return ArchiveIndex(PACKAGE, members, pairs)

    def checked(self, index, files):
        if (type(index) is not ArchiveIndex or index.codec_id != PACKAGE
                or type(index.state) is not tuple or len(index.state) != len(files)
                or tuple(m.key for m in index.members) != files
                or any(index._members_by_key.get(m.key) is not m for m in index.members)):
            raise GameAssetError('snapshot', 'Invalid Zodiac Trial package snapshot')
        return dict(zip(files, index.state, strict=True))

    def read_member(self, sources, index, name, output, config, *, context):
        files, streams, raw = self.inputs(sources, config, context)
        pairs = self.checked(index, files)
        if name not in pairs or any(aliases(output, source) for source in streams.values()):
            raise GameAssetError('stream', 'Zodiac Trial member needs a separate output')
        compiled = BytesIO()
        self.pair.read_member({name: streams[name], name[:-1]: streams[name[:-1]]}, pairs[name],
                              'compiled', compiled, self.pair_config(name, config), context=context)
        self.pair.write(output, self.projection_magic(name, config) + SIZE.pack(len(raw)) + raw)
        self.pair.write(output, compiled.getvalue())
        self.checked(index, files)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        files, streams, raw = self.inputs(sources, config, context)
        pairs = self.checked(index, files)
        changes, sinks = mapping(replacements, len(files)), mapping(outputs, 2*len(files))
        if set(changes) - set(files) or set(sinks) != set(streams):
            raise GameAssetError('sources', 'Zodiac Trial rebuild requires all exact outputs')
        replacements = {}
        for name, candidate in changes.items():
            if any(aliases(candidate, part) for part in (*streams.values(), *sinks.values())):
                raise GameAssetError('stream', 'Zodiac Trial document aliases a native file')
            try:
                definition, compiled = split(self.pair.read(candidate, 64 * 1024**2), self.projection_magic(name, config))
            except FormatError as exc:
                raise GameAssetError('variant', 'Invalid Zodiac Trial local projection') from exc
            if definition != raw:
                raise GameAssetError('metadata', 'Zodiac Trial declarations cannot be replaced')
            replacements[name] = BytesIO(compiled)
        for name, pair in pairs.items():
            names = (name, name[:-1])
            self.pair.rebuild({key: streams[key] for key in names}, pair,
                              {'compiled': replacements[name]} if name in replacements else {},
                              {key: sinks[key] for key in names}, self.pair_config(name, config), context=context)
        self.checked(index, files)
