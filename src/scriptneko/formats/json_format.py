"""Recipe-driven JSON tree import with frozen, exact write destinations."""

from copy import deepcopy
from dataclasses import dataclass
import codecs
import json
import math
import re

from .contracts import Diagnostic, Document, FormatError, Unit, MAX_DOCUMENT_BYTES
from .json_mapping import (
    MISSING, check_units, diagnostic_location, failure, get, pointer, preflight_json, record_id,
    resolve_pointer, resolve_ref, scalar_id, select_records, validate_json_config,
)
from .text import Text

_ENCODING_CHUNK_CHARACTERS = 8192


@dataclass(frozen=True, slots=True)
class _Number:
    """Only constructed by the JSON decoder from validated numeric literals."""
    literal: str


def _tokens(value, encoder, indent, depth=0):
    if isinstance(value, _Number):
        yield value.literal
    elif isinstance(value, (list, dict)):
        obj = isinstance(value, dict)
        yield '{' if obj else '['
        items = value.items() if obj else enumerate(value)
        for index, (key, child) in enumerate(items):
            if index:
                yield ',' if indent else ', '
            if indent:
                yield '\n' + indent * (depth + 1)
            if obj:
                yield encoder.encode(key)
                yield ': '
            yield from _tokens(child, encoder, indent, depth + 1)
        if indent and value:
            yield '\n' + indent * depth
        yield '}' if obj else ']'
    else:
        yield encoder.encode(value)


def _encoded_json(data, text, *, indent=None, escape_unicode=False):
    """Stream encoded chunks into a bounded output; never join Unicode JSON."""
    encoder = codecs.getincrementalencoder(text.encoding)(errors='strict')
    output = bytearray()
    newline = text.newline

    def append(value):
        if len(output) + len(value) > MAX_DOCUMENT_BYTES:
            failure('JSON output exceeds the 64 MiB document limit', '', 'limit')
        output.extend(value)

    def write(value):
        for start in range(0, len(value), _ENCODING_CHUNK_CHARACTERS):
            chunk = value[start:start + _ENCODING_CHUNK_CHARACTERS]
            if newline != '\n':
                chunk = chunk.replace('\n', newline)
            append(encoder.encode(chunk))

    try:
        append(text.bom)
        serializer = json.JSONEncoder(ensure_ascii=escape_unicode, allow_nan=False)
        for token in _tokens(data, serializer, indent):
            write(token)
        if text.content.endswith(('\r', '\n')):
            # write() translates serializer LF into the input newline exactly.
            write('\n')
        append(encoder.encode('', final=True))
        return bytes(output)
    except UnicodeError as error:
        output.clear()
        raise FormatError('encoding', 'JSON content cannot be represented in the selected document encoding') from error
    except (ValueError, RecursionError, OverflowError) as error:
        output.clear()
        if isinstance(error, FormatError):
            raise
        raise FormatError('json', 'JSON snapshot cannot be serialized safely') from error
    finally:
        # An encoding retry must not retain a partly produced byte buffer via
        # the exception traceback. Successful output has its own bounded copy.
        output.clear()


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise FormatError('duplicate_key', 'Duplicate JSON object key', key)
        result[key] = value
    return result


def finite_float(value):
    result = float(value)
    if not math.isfinite(result):
        raise FormatError('json', 'JSON number exceeds the finite numeric range')
    return result


def nonfinite(value):
    raise FormatError('json', 'Nonfinite JSON number', value)


def text_value(value, location, *, optional=False):
    if optional and (value is MISSING or value is None):
        return None
    if not isinstance(value, str):
        failure('JSON dialogue text must be a string or null', diagnostic_location(location), 'text')
    try:
        value.encode('utf-8')
    except UnicodeError as error:
        raise FormatError('text', 'JSON text must contain valid Unicode', diagnostic_location(location)) from error
    return value


def metadata_value(value, location, *, preserve_empty=False):
    if value is MISSING or value is None or (value == '' and not preserve_empty):
        return None
    if type(value) not in (str, int, float, bool):
        failure('JSON character metadata must be scalar text, number or boolean', diagnostic_location(location), 'structure')
    result = str(value)
    text_value(result, location)
    return result


@dataclass(frozen=True)
class JsonReference:
    record: tuple
    source: tuple
    destination: tuple
    target_field: str


@dataclass(frozen=True)
class JsonState:
    text: Text
    data: object
    references: dict
    config: dict


class JsonFormat:
    api_version = 1
    format_id = 'json'

    @staticmethod
    def _gender(value, gender_map):
        if value is None:
            return 'unknown'
        code = value.strip().casefold()
        return gender_map.get(code, {'m': 'M', 'male': 'M', 'f': 'F', 'female': 'F'}.get(code, 'unknown'))

    @staticmethod
    def _target(data, record, sources, mapping):
        targets = mapping.get('targets', [])
        if not targets:
            _, source_path = sources
            return None, source_path, None
        existing, missing, invalid = [], [], []
        for target in targets:
            value, path = resolve_pointer(data, record, target)
            if value is not MISSING:
                if value is None or isinstance(value, str):
                    text_value(value, path, optional=True)
                    existing.append((value, path, target))
                else:
                    invalid.append(path)
            elif path is not None and path and isinstance(get(data, path[:-1]), dict):
                missing.append((None, path, target))
        selected = next((value for value in existing if value[0] not in (None, '')), None)
        selected = selected or (existing[0] if existing else None) or (missing[0] if missing else None)
        if selected is None:
            if invalid:
                failure('JSON target alternatives must select a string/null or a new object leaf; containers and other scalar types cannot be overwritten', pointer(invalid[0]), 'text')
            failure('No writable JSON target: choose an existing string/null or a new leaf under an existing object', pointer(record), 'structure')
        return selected

    @staticmethod
    def _characters(data, mapping, protected):
        specification = mapping.get('characters')
        if specification is None:
            return {}
        result = {}
        for path, _ in select_records(data, specification['records']):
            identity, id_path = record_id(data, path, specification['id'])
            if id_path is not None and get(data, id_path) is not MISSING:
                protected.add(id_path)
            if identity is None:
                continue
            if identity in result:
                failure('Duplicate character lookup ID', identity, 'duplicate_key')
            values = {}
            for name in ('name', 'gender'):
                if name in specification:
                    value, field_path = resolve_ref(data, path, specification[name])
                    values[name] = metadata_value(value, field_path or path, preserve_empty=name == 'name')
                    if field_path is not None and value is not MISSING:
                        protected.add(field_path)
            result[identity] = values
        return result

    def parse(self, raw, config):
        config = validate_json_config(config)
        mapping, gender_map = config['mapping'], config.get('gender_map', {})
        text = Text.decode(raw, config)
        preflight_json(text.content)
        try:
            data = json.loads(text.content, object_pairs_hook=unique_object,
                              parse_float=finite_float, parse_constant=nonfinite)
        except json.JSONDecodeError as error:
            raise FormatError('json', 'Invalid JSON', f'line {error.lineno}, column {error.colno}') from error
        except RecursionError as error:
            raise FormatError('limit', 'JSON nesting exceeds the safe decoding limit') from error
        except (ValueError, OverflowError) as error:
            if isinstance(error, FormatError):
                raise
            raise FormatError('json', 'Invalid JSON numeric value') from error
        units, references, protected, skipped, unresolved = [], {}, set(), 0, 0
        characters = self._characters(data, mapping, protected)
        for path, _ in select_records(data, mapping['records']):
            if any(resolve_ref(data, path, value)[0] in (MISSING, None) for value in mapping.get('required', [])):
                skipped += 1
                continue
            matched = True
            for condition in mapping.get('filters', []):
                actual, _ = resolve_ref(data, path, condition['value'])
                expected = condition['equals']
                # JSON booleans do not compare equal to 0/1.
                same_type = type(actual) is type(expected) or (
                    type(actual) in (int, float) and type(expected) in (int, float))
                if actual is MISSING or not same_type or actual != expected:
                    matched = False
                    break
            if not matched:
                skipped += 1
                continue
            identity, id_path = record_id(data, path, mapping['id'])
            if identity is None:
                skipped += 1
                continue
            text_value(identity, path)
            if id_path is not None:
                protected.add(id_path)
            source_values, invalid_sources = [], []
            for source in mapping['sources']:
                value, field_path = resolve_ref(data, path, source)
                if value is MISSING or value is None:
                    continue
                if isinstance(value, str):
                    source_values.append((text_value(value, field_path), field_path))
                else:
                    invalid_sources.append(field_path)
            selected_source = next((item for item in source_values if item[0] != ''), None)
            selected_source = selected_source or (source_values[0] if source_values else None)
            if selected_source is None:
                if invalid_sources:
                    failure('JSON source alternatives must select string text; no configured alternative contains a string', pointer(invalid_sources[0]), 'text')
                skipped += 1
                continue
            if identity in references:
                failure('Duplicate dialogue ID; choose path IDs for repeated chapter identifiers', identity, 'duplicate_key')
            target, destination, _ = self._target(data, path, selected_source, mapping)
            if mapping.get('target_mode') == 'overwrite':
                # Write destinations remain frozen, but their previous content
                # is source/game data, not evidence of a saved translation.
                target = None
            values = {}
            for name in ('speaker', 'gender'):
                if name in mapping:
                    value, field_path = resolve_ref(data, path, mapping[name])
                    values[name] = metadata_value(value, field_path or path, preserve_empty=name == 'speaker')
                    if field_path is not None and value is not MISSING:
                        protected.add(field_path)
            if 'characters' in mapping:
                link, link_path = resolve_ref(data, path, mapping['characters']['link'])
                character_key = scalar_id(link, link_path or path)
                if link_path is not None and link is not MISSING:
                    protected.add(link_path)
                character = characters.get(character_key)
                if character_key is not None and character is None:
                    unresolved += 1
                if character:
                    if values.get('speaker') is None:
                        values['speaker'] = character.get('name')
                    values['gender'] = values.get('gender') or character.get('gender')
            check_units(len(units) + 1)
            units.append(Unit(identity, selected_source[0], target, values.get('speaker'),
                              self._gender(values.get('gender'), gender_map), len(units)))
            references[identity] = JsonReference(path, selected_source[1], destination,
                                                 pointer(destination))
        self._validate_destinations(references, protected)
        diagnostics = []
        if skipped:
            diagnostics.append(Diagnostic('json_skipped', f'{skipped} selected records omitted by filters or missing ID/text', '', 'warning'))
        if unresolved:
            diagnostics.append(Diagnostic('json_character_missing', f'{unresolved} dialogue character IDs were not found in the character catalog', '', 'warning'))
        return Document(self.format_id, raw, tuple(units), JsonState(text, data, references, config), tuple(diagnostics))

    @staticmethod
    def _validate_destinations(references, protected):
        # A trie detects duplicates/ancestor conflicts in O(total path length),
        # rather than quadratic comparisons across 100000 dialogue units.
        trie = {}
        for key, reference in references.items():
            node = trie
            for part in reference.destination:
                if None in node:
                    failure('JSON target overlaps another dialogue destination', pointer(reference.destination), 'structure')
                node = node.setdefault(part, {})
            if node:
                failure('JSON target overlaps another dialogue destination', pointer(reference.destination), 'structure')
            node[None] = key
        for field in protected:
            node = trie
            for part in field:
                if None in node:
                    failure('JSON target would overwrite an ID or character metadata field', pointer(field), 'structure')
                if part not in node:
                    break
                node = node[part]
            else:
                if node:
                    failure('JSON target would overwrite an ID or character metadata field', pointer(field), 'structure')

    @staticmethod
    def preview_rows(document, config=None, limit=5):
        return [deepcopy(get(document.state.data, document.state.references[unit.key].record))
                for unit in document.units[:limit]]

    @staticmethod
    def preview_targets(document, limit=5):
        return [document.state.references[unit.key].target_field for unit in document.units[:limit]]

    @staticmethod
    def preview_records(document, limit=5):
        return [pointer(document.state.references[unit.key].record) for unit in document.units[:limit]]

    def render(self, document, translations, config):
        configured = validate_json_config(config)
        if configured != document.state.config:
            failure('JSON recipe differs from the parsed snapshot; parse again before export', 'config', 'structure')
        text = document.state.text
        # Rebuild the writable tree from the immutable, preflighted snapshot.
        # Mapping and previews use normal Python numbers. Writeback must not
        # convert untouched decimals through binary float, even for new keys.
        data = json.loads(text.content, parse_float=_Number, parse_int=_Number,
                          parse_constant=nonfinite, object_pairs_hook=unique_object)
        for key, translation in translations.items():
            destination = document.state.references[key].destination
            if not destination:
                data = translation
            else:
                parent = get(data, destination[:-1])
                parent[destination[-1]] = translation
        # Unknown fields and array order survive; lexical spacing may change.
        match = re.search(r'[\r\n]([ \t]+)\S', text.content)
        indent = (match[1] if match.end(1) - match.start(1) <= 8 else '  ') if match else None
        try:
            return _encoded_json(data, text, indent=indent)
        except FormatError as error:
            if error.diagnostic.code != 'encoding':
                raise
            # JSON Unicode escapes are lossless even in a legacy byte codec.
            # Opaque metadata may already use them for unrepresentable text.
            return _encoded_json(data, text, indent=indent, escape_unicode=True)
