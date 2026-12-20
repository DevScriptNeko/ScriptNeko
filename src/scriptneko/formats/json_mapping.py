"""Bounded JSON tree mappings; selectors are data, never executable expressions.

Field references use RFC 6901 JSON Pointer. Record selectors use literal
segments and explicit traversal tokens, so keys named ``*`` remain literal.
"""

from copy import deepcopy
from functools import lru_cache
import codecs
import math

from .contracts import FormatError, MAX_DOCUMENT_UNITS

MAX_JSON_DEPTH = 128
MAX_JSON_NODES = 1000000
MAX_SELECTOR_TOKENS = 32
MAX_SELECTOR_VISITS = 2000000
MAX_POINTER_LENGTH = 8192
MISSING = object()


def failure(message, location='config.mapping', code='recipe'):
    raise FormatError(code, message, location)


def pointer_parts(value, location='config.mapping'):
    if not isinstance(value, str) or len(value) > MAX_POINTER_LENGTH:
        failure('JSON Pointer must be text up to 8192 characters', location)
    if value == '':
        return ()
    if not value.startswith('/'):
        failure('JSON Pointer must be empty or start with /', location)
    try:
        return _decoded_pointer(value)
    except FormatError as error:
        raise FormatError(error.diagnostic.code, error.diagnostic.message, location) from error


@lru_cache(maxsize=256)
def _decoded_pointer(value):
    """Bounded cache avoids decoding the same configured pointer per record."""
    parts = []
    for token in value[1:].split('/'):
        decoded, index = [], 0
        while index < len(token):
            if token[index] == '~':
                if index + 1 >= len(token) or token[index + 1] not in '01':
                    failure('JSON Pointer permits only ~0 and ~1 escapes')
                decoded.append('~' if token[index + 1] == '0' else '/')
                index += 2
            else:
                decoded.append(token[index])
                index += 1
        parts.append(''.join(decoded))
    if len(parts) > MAX_JSON_DEPTH:
        failure('JSON Pointer exceeds 128 segments')
    return tuple(parts)


def pointer(path):
    return ''.join('/' + str(part).replace('~', '~0').replace('/', '~1') for part in path)


def diagnostic_location(location):
    """Format internal tuple paths only when a validation error needs them."""
    return pointer(location) if isinstance(location, tuple) else location


def _ref(value, location):
    if not isinstance(value, dict) or set(value) - {'scope', 'pointer', 'levels'} or 'pointer' not in value:
        failure('Field reference requires a JSON Pointer and optional scope', location)
    scope = value.get('scope', 'record')
    if scope not in ('record', 'root', 'ancestor'):
        failure('Field reference scope must be record, root or ancestor', location)
    pointer_parts(value['pointer'], location + '.pointer')
    if 'levels' in value and (scope != 'ancestor' or type(value['levels']) is not int or not 1 <= value['levels'] <= MAX_JSON_DEPTH):
        failure('Ancestor levels must be an integer between 1 and 128', location + '.levels')


def _selector(value, location):
    if not isinstance(value, list) or len(value) > MAX_SELECTOR_TOKENS:
        failure('Record selector must be an array of at most 32 segments', location)
    for index, token in enumerate(value):
        if isinstance(token, str) and len(token) <= MAX_POINTER_LENGTH:
            continue
        if type(token) is int and 0 <= token < MAX_JSON_NODES:
            continue
        if isinstance(token, dict) and (token == {'each': True} or token == {'descendants': True}) and all(type(v) is bool for v in token.values()):
            continue
        failure('Selector segment must be a literal key/index, each or descendants token', f'{location}.{index}')


def _id(value, location):
    if not isinstance(value, dict) or set(value) - {'mode', 'value'} or value.get('mode') not in ('path', 'key', 'field'):
        failure('ID mapping requires mode path, key or field', location)
    if value['mode'] == 'field':
        _ref(value.get('value'), location + '.value')
    elif 'value' in value:
        failure('Only field IDs have a value reference', location + '.value')


def normalize_gender_map(value):
    if not isinstance(value, dict):
        failure('gender_map must map text values to gender codes', 'config.gender_map')
    normalized = {}
    for key, gender in value.items():
        if not isinstance(key, str) or not isinstance(gender, str):
            failure('gender_map must map text values to gender codes', 'config.gender_map')
        identity = key.strip().casefold()
        code = {'m': 'M', 'male': 'M', 'f': 'F', 'female': 'F', 'unknown': 'unknown'}.get(gender.strip().casefold())
        if code is None:
            failure('Gender code must be M, F or unknown', 'config.gender_map')
        if identity in normalized and normalized[identity] != code:
            failure('Conflicting case-insensitive gender_map values', 'config.gender_map')
        normalized[identity] = code
    return normalized


def validate_json_config(config):
    if not isinstance(config, dict) or set(config) - {'mapping', 'encoding', 'gender_map', 'skip_existing_targets'}:
        failure('JSON config requires canonical mapping; unknown or retired options are not accepted', 'config')
    if 'encoding' in config and (not isinstance(config['encoding'], str) or not config['encoding']):
        failure('encoding must be nonempty text', 'config.encoding')
    try:
        codec = codecs.lookup(config.get('encoding', 'utf-8'))
        if codec.name in ('idna', 'punycode') or not getattr(codec, '_is_text_encoding', True):
            failure('JSON requires a document text encoding; label and binary transform codecs are not supported', 'config.encoding', 'encoding')
        if codec.incrementalencoder is None:
            failure('JSON document encoding requires an incremental encoder', 'config.encoding', 'encoding')
    except LookupError as error:
        raise FormatError('encoding', 'Unknown JSON document encoding', 'config.encoding') from error
    if 'skip_existing_targets' in config and type(config['skip_existing_targets']) is not bool:
        failure('skip_existing_targets must be boolean', 'config.skip_existing_targets')
    mapping = config.get('mapping')
    if not isinstance(mapping, dict) or set(mapping) - {'records', 'id', 'sources', 'targets', 'target_mode', 'speaker', 'gender', 'required', 'filters', 'characters'}:
        failure('JSON mapping has unknown options')
    if 'target_mode' in mapping and mapping['target_mode'] not in ('separate', 'overwrite'):
        failure('target_mode must be separate or overwrite', 'config.mapping.target_mode')
    _selector(mapping.get('records'), 'config.mapping.records')
    _id(mapping.get('id'), 'config.mapping.id')
    for name in ('sources', 'required'):
        values = mapping.get(name, [])
        if not isinstance(values, list) or len(values) > 32 or (name == 'sources' and not values):
            failure('Source/required mappings must be arrays of at most 32 field references', 'config.mapping.' + name)
        for index, value in enumerate(values):
            _ref(value, f'config.mapping.{name}.{index}')
    targets = mapping.get('targets', [])
    if not isinstance(targets, list) or len(targets) > 32:
        failure('Targets must be an array of at most 32 JSON Pointers', 'config.mapping.targets')
    if mapping.get('target_mode') == 'separate' and not targets:
        failure('Separate translation mode requires a nonempty target pointer list', 'config.mapping.targets')
    for index, value in enumerate(targets):
        pointer_parts(value, f'config.mapping.targets.{index}')
    if len(set(targets)) != len(targets):
        failure('Duplicate target pointers', 'config.mapping.targets')
    for name in ('speaker', 'gender'):
        if name in mapping:
            _ref(mapping[name], 'config.mapping.' + name)
    filters = mapping.get('filters', [])
    if not isinstance(filters, list) or len(filters) > 32:
        failure('Filters must be an array of at most 32 comparisons', 'config.mapping.filters')
    for index, value in enumerate(filters):
        location = f'config.mapping.filters.{index}'
        if not isinstance(value, dict) or set(value) != {'value', 'equals'}:
            failure('Filter requires value and equals', location)
        _ref(value['value'], location + '.value')
        scalar = value['equals']
        if scalar is not None and type(scalar) not in (str, int, float, bool):
            failure('Filter comparison must be a JSON scalar', location + '.equals')
        if type(scalar) is float and not math.isfinite(scalar):
            failure('Filter comparison must be finite', location + '.equals')
    characters = mapping.get('characters')
    if 'characters' in mapping:
        if not isinstance(characters, dict) or set(characters) - {'records', 'id', 'link', 'name', 'gender'}:
            failure('Character lookup has unknown options', 'config.mapping.characters')
        _selector(characters.get('records'), 'config.mapping.characters.records')
        _id(characters.get('id'), 'config.mapping.characters.id')
        _ref(characters.get('link'), 'config.mapping.characters.link')
        if not any(name in characters for name in ('name', 'gender')):
            failure('Character lookup requires name or gender', 'config.mapping.characters')
        for name in ('name', 'gender'):
            if name in characters:
                _ref(characters[name], 'config.mapping.characters.' + name)
    result = deepcopy(config)
    if 'gender_map' in result:
        result['gender_map'] = normalize_gender_map(result['gender_map'])
    return result


def upgrade_flat_json_config(config):
    """Explicit storage migration only; the runtime never accepts flat recipes."""
    if not isinstance(config, dict):
        failure('JSON config must be an object', 'config')
    if 'mapping' in config:
        return validate_json_config(config)
    allowed = {'encoding', 'gender_map', 'skip_existing_targets', 'text_path', 'id_field', 'text_field', 'speaker_field', 'gender_field', 'required_fields', 'fallback_text_fields', 'target_text_fields', 'target_text_field'}
    if set(config) - allowed:
        failure('Cannot migrate unknown JSON options; review the recipe explicitly', 'config')
    if not isinstance(config.get('id_field'), str) or not config['id_field'] or not isinstance(config.get('text_field'), str) or not config['text_field']:
        failure('Flat JSON migration requires id_field and text_field', 'config')
    text_path = config.get('text_path', '')
    if not isinstance(text_path, str):
        failure('Flat text_path must be text', 'config.text_path')
    segments = [part for part in text_path.split('.') if part]
    for part in segments:
        if part.isdigit() and (not part.isascii() or (part != '0' and part.startswith('0'))):
            failure('Ambiguous historical numeric text_path segment; map the actual object key or array index explicitly', 'config.text_path')
    def field(name):
        if not isinstance(name, str):
            failure('Flat field name must be text', 'config')
        return {'pointer': pointer((name,))}
    targets = list(config.get('target_text_fields', []))
    if config.get('target_text_field'):
        targets.append(config['target_text_field'])
    mapping = dict(records=segments + [{'each': True}],
        id={'mode': 'key'} if config['id_field'] == '__key_id' else {'mode': 'field', 'value': field(config['id_field'])},
        sources=[field(name) for name in dict.fromkeys([config['text_field'], *config.get('fallback_text_fields', [])])])
    # Historical JSON defaults write to configured text_field, even when a
    # fallback supplied the source. Preserve that destination during adoption.
    mapping['targets'] = [pointer((name,)) for name in dict.fromkeys(targets or [config['text_field']])]
    if not targets:
        mapping['target_mode'] = 'overwrite'
    for name in ('speaker', 'gender'):
        if config.get(name + '_field'):
            mapping[name] = field(config[name + '_field'])
    if config.get('required_fields'):
        mapping['required'] = [field(name) for name in config['required_fields']]
    return validate_json_config({name: deepcopy(config[name]) for name in ('encoding', 'gender_map', 'skip_existing_targets') if name in config} | {'mapping': mapping})


def preflight_json(text):
    """Bound depth and JSON value/container nodes before allocating the tree.

    Object keys label nodes rather than count as additional values. This keeps
    the existing 100000-unit capacity useful for normal id/text records.
    """
    depth = nodes = 0
    quoted = atom = False
    position = 0
    while position < len(text):
        if quoted:
            # Search spans never overlap. Only the adjacent backslash run is
            # revisited, so each quoted character is inspected at most twice.
            # Invalid escapes still belong to the unchanged JSON decoder.
            closing = text.find('"', position)
            if closing < 0:
                return
            preceding = closing - 1
            while preceding >= position and text[preceding] == '\\':
                preceding -= 1
            if (closing - preceding - 1) % 2:
                position = closing + 1
                continue
            position = closing
        character = text[position]
        position += 1
        if quoted:
            quoted = False
            following = position
            while following < len(text) and text[following].isspace():
                following += 1
            if following == len(text) or text[following] != ':':
                nodes += 1
                if nodes > MAX_JSON_NODES:
                    failure(f'JSON exceeds {MAX_JSON_NODES} value/container nodes', '', 'limit')
            continue
        if character == '"':
            quoted, atom = True, False
        elif character in '[{':
            depth += 1
            nodes += 1
            atom = False
            if depth > MAX_JSON_DEPTH:
                failure('JSON nesting exceeds 128 levels', '', 'limit')
        elif character in ']}':
            depth -= 1
            atom = False
        elif character.isspace() or character in ',:':
            atom = False
        elif not atom:
            nodes += 1
            atom = True
        if nodes > MAX_JSON_NODES:
            failure(f'JSON exceeds {MAX_JSON_NODES} value/container nodes', '', 'limit')


def get(data, path):
    current = data
    for part in path:
        if isinstance(current, dict) and isinstance(part, str) and part in current:
            current = current[part]
        elif isinstance(current, list) and type(part) is int and 0 <= part < len(current):
            current = current[part]
        else:
            return MISSING
    return current


def _index(token):
    if isinstance(token, str) and len(token) <= 6 and token.isascii() and token.isdigit() and (token == '0' or not token.startswith('0')):
        return int(token)
    return None


def resolve_pointer(data, base, value):
    path, current = base, get(data, base)
    for token in pointer_parts(value):
        if isinstance(current, dict):
            part = token
            current = current.get(part, MISSING)
        elif isinstance(current, list):
            part = _index(token)
            if part is None or part >= len(current):
                return MISSING, None
            current = current[part]
        else:
            return MISSING, None
        path += (part,)
    return current, path


def resolve_ref(data, record, value):
    scope = value.get('scope', 'record')
    base = record if scope == 'record' else ()
    if scope == 'ancestor':
        levels = value.get('levels', 1)
        if levels > len(record):
            return MISSING, None
        base = record[:-levels]
    return resolve_pointer(data, base, value['pointer'])


def children(node, path):
    if isinstance(node, dict):
        return [(path + (key,), value) for key, value in node.items()]
    if isinstance(node, list):
        return [(path + (index,), value) for index, value in enumerate(node)]
    return []


def select_records(data, selector):
    selected, visits = [((), data)], 0
    for token in selector:
        following, seen = [], set()
        for path, node in selected:
            visits += 1
            if isinstance(token, dict) and 'descendants' in token:
                stack = [(path, node)]
                candidates = []
                while stack:
                    item = stack.pop()
                    visits += 1
                    if visits > MAX_SELECTOR_VISITS:
                        failure('JSON selector exceeds traversal budget', pointer(path), 'limit')
                    candidates.append(item)
                    stack.extend(reversed(children(item[1], item[0])))
            elif isinstance(token, dict):
                candidates = children(node, path)
            elif isinstance(node, dict) and isinstance(token, str) and token in node:
                candidates = [(path + (token,), node[token])]
            elif isinstance(node, list):
                index = token if type(token) is int else _index(token)
                candidates = [(path + (index,), node[index])] if index is not None and index < len(node) else []
            else:
                candidates = []
            for candidate in candidates:
                visits += 1
                if visits > MAX_SELECTOR_VISITS:
                    failure('JSON selector exceeds traversal budget', pointer(candidate[0]), 'limit')
                if candidate[0] in seen:
                    failure('JSON selector selects the same node more than once', pointer(candidate[0]), 'structure')
                seen.add(candidate[0])
                following.append(candidate)
        selected = following
    return selected


def scalar_id(value, location):
    if value is MISSING or value is None or value == '':
        return None
    if type(value) not in (str, int):
        failure('JSON ID must be a string or integer; booleans and containers are invalid', diagnostic_location(location), 'key')
    return str(value)


def record_id(data, record, specification):
    mode = specification['mode']
    if mode == 'path':
        return 'json:' + pointer(record), None
    if mode == 'key':
        if not record:
            failure('Root scalar has no key; choose path or field ID', '', 'key')
        return scalar_id(record[-1], record), None
    value, path = resolve_ref(data, record, specification['value'])
    return scalar_id(value, path or record), path


def check_units(count):
    if count > MAX_DOCUMENT_UNITS:
        failure('JSON exceeds 100000 dialogue units', '', 'limit')
