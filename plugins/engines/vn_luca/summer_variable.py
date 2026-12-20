# SPDX-License-Identifier: GPL-3.0-only
"""Prepare fixed-provenance variable text edits and consume them in the package."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from struct import pack

from scriptneko.sdk import FormatError, GameAssetError, NativePackageContext
from .archive import _aliases, _empty_output, _fail, _length, _write
from .checksum import XXH64
from .loopers_dialogue import records
from .script import _same
from .summer_display import body_editable, label, SummerDisplayDialogue, SummerDisplayStory, VARIANT as FIXED_DISPLAY
from .summer_relocation import build_records, project_source, rebuild, traverse
from .summer_story import FILES, MAGIC, PARAM, PREFIX_SIZE, SCRIPT


FORMAT = 'vn_luca:summer-rb-en-variable-display-text'
PACKAGE = 'vn_luca:summer-rb-en-variable-story'
CONFIG = {'variant': 'summer-rb-native-relocation-en-1.4.2.1'}


def alterations(current, translations):
    if not isinstance(translations, Mapping):
        raise FormatError('text', 'Summer Pockets requires translated text by native field')
    original = {unit.key: unit for unit in current.units}
    if set(translations) - original.keys():
        raise FormatError('unknown_key', 'Summer Pockets target names an absent native field')
    spans = {span.key: span for span in current.state.spans}
    replacements = {}
    for key, text in translations.items():
        unit = original[key]
        source = unit.source
        if text == source:
            continue
        if type(text) is not str or not text:
            raise FormatError('text', 'Keep each translated field nonempty', key)
        is_message = '/op-036/' in key
        before = label(source) if is_message else None
        after = label(text) if is_message else None
        if before and after:
            if (source[:before.start('body')] != text[:after.start('body')]
                    or not body_editable(before['body']) or not body_editable(after['body'])):
                raise FormatError('unsupported_control', 'Keep the source name and its native controls', key)
        elif before or after or not body_editable(source) or not body_editable(text):
            raise FormatError('unsupported_control', 'Keep all unqualified native markup and source labels unchanged', key)
        field = spans[key]
        try:
            encoded = text.encode(field.encoding, 'strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'A translated text field requires valid native Unicode', key) from error
        if not 0 < len(encoded) <= 32767:
            raise FormatError('limit', 'The translated Summer Pockets field exceeds its byte budget', key)
        if field.encoding == 'utf-8':
            count = 65536 - len(encoded)
        else:
            count = len(encoded) // 2
        if unit.order in replacements:
            raise FormatError('structure', 'Multiple editable source fields share this opcode', key)
        replacements[unit.order] = (field.start - 2, field.end, pack('<H', count) + encoded)
    return replacements


class SummerVariableDialogue(SummerDisplayDialogue):
    format_id = FORMAT

    def __init__(self):
        super().__init__()
        self.fixed = SummerDisplayDialogue()

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError('config', 'Select the exact Summer Pockets variable English scenario')

    def parse(self, raw, config):
        self.validate_config(config)
        # Keep the qualified 1.4 speaker projection, including its stable unit
        # identifiers and display-marker grammar for texts offered for editing.
        result = self.fixed.parse(raw, FIXED_DISPLAY)
        return replace(result, format_id=self.format_id)

    def render(self, document, translations, config):
        fresh = self.parse(document.raw, config)
        if not _same(document, fresh):
            raise FormatError('snapshot', 'Summer Pockets variable export requires a canonical original document')
        old = document.raw[PREFIX_SIZE:]
        substitutions = alterations(fresh, translations)
        if not substitutions:
            return document.raw
        data, _ = build_records(old, records(old), substitutions)
        result = document.raw[:PREFIX_SIZE] + data
        verified = self.parse(result, config)
        wanted = [(unit.key, translations.get(unit.key, unit.source), unit.speaker) for unit in fresh.units]
        if [(unit.key, unit.source, unit.speaker) for unit in verified.units] != wanted:
            raise FormatError('structure', 'Summer Pockets variable edit changed an opcode, field or source name')
        return result


class SummerVariableStory(SummerDisplayStory):
    codec_id = PACKAGE

    def __init__(self):
        super().__init__()
        self.dialogue = SummerVariableDialogue()

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale != 'en':
            _fail('context', 'Summer Pockets variable-length story requires English source locale')

    def source_coordinates(self, source, scenes):
        graph = {}
        for row in scenes.values():
            raw = self._read(source, row)
            graph[row.name] = traverse(raw)
        return graph, {name: info[1] for name, info in graph.items()}

    def read_members(self, sources, index, keys, open_output, config, *, context):
        archive, scenes, roster, _, _ = self.checked(sources, index, config, context)
        if type(keys) is not tuple or len(set(keys)) != len(keys) or set(keys) - scenes.keys():
            _fail('members', 'Summer Pockets scenario projection requires distinct known keys')
        source = sources[SCRIPT]
        try:
            graph, by_name = self.source_coordinates(source, scenes)
            for key in keys:
                row = scenes[key]
                original = self._read(source, row)
                checksum = XXH64()
                checksum.update(original)
                self.archive._verify_checksum(archive, row, checksum)
                projected = project_source(original, graph[row.name], by_name)
                with open_output(key) as output:
                    _empty_output(source, output)
                    _write(output, MAGIC + roster)
                    for chunk in self.archive._blocks(BytesIO(projected), 0, len(projected)):
                        _write(output, chunk)
        except (ValueError, KeyError) as error:
            raise GameAssetError('branch', 'Summer Pockets original branch ordinals could not be projected') from error

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        _, scenes, roster, _, _ = self.checked(sources, index, config, context)
        if (not isinstance(replacements, Mapping) or set(replacements) - scenes.keys()
                or not isinstance(outputs, Mapping) or set(outputs) != FILES):
            _fail('sources', 'Summer Pockets variable export requires original scenes and both local outputs')
        streams = (*sources.values(), *outputs.values(), *replacements.values())
        if any(_aliases(a, b) for i, a in enumerate(streams) for b in streams[i + 1:]):
            _fail('stream', 'Summer Pockets variable export requires independent streams')

        updates = {}
        try:
            graph, by_name = self.source_coordinates(sources[SCRIPT], scenes) if replacements else ({}, {})
        except (ValueError, KeyError) as error:
            raise GameAssetError('branch', 'Summer Pockets original branch ordinals could not be projected') from error
        for key, stream in replacements.items():
            row = scenes[key]
            native = self._read(sources[SCRIPT], row)
            size = _length(stream)
            if not PREFIX_SIZE + 4 <= size <= PREFIX_SIZE + 16 * 1024**2:
                _fail('bounds', 'Summer Pockets translated scene exceeds its byte budget')
            before_raw = MAGIC + roster + project_source(native, graph[row.name], by_name)
            after_raw = self.archive._read(stream, 0, size)
            if after_raw == before_raw:
                continue
            try:
                before = self.dialogue.parse(before_raw, config)
                after = self.dialogue.parse(after_raw, config)
                translations = {a.key: b.source for a, b in zip(before.units, after.units, strict=True) if a.source != b.source}
                if self.dialogue.render(before, translations, config) != after_raw:
                    _fail('variant', 'Summer Pockets scene changed bytes outside authorized language fields')
                updates[key] = alterations(before, translations)
            except (FormatError, ValueError) as error:
                raise GameAssetError('variant', 'Summer Pockets translated native structure failed verification') from error

        source_size = _length(sources[SCRIPT])
        source_bytes = self.archive._read(sources[SCRIPT], 0, source_size)
        unchanged = self.archive._read(sources[PARAM], 0, _length(sources[PARAM]))
        if (sha256(source_bytes).digest(), sha256(unchanged).digest()) != index.state:
            _fail('conflict', 'Summer Pockets original files changed while exporting')
        try:
            rebuild(BytesIO(source_bytes), outputs[SCRIPT], updates)
        except (ValueError, KeyError) as error:
            raise GameAssetError('branch', 'A Summer Pockets native target was not semantically relocatable') from error
        _empty_output(sources[PARAM], outputs[PARAM])
        for chunk in self.archive._blocks(BytesIO(unchanged), 0, len(unchanged)):
            _write(outputs[PARAM], chunk)
