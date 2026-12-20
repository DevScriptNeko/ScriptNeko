"""Bounded metadata parsers. No binary game data, network or account sources."""
import hashlib
import json
import re

from .models import ManifestEvidence
from .paths import GameLibraryPathError, file_identity, open_readonly

MAX_METADATA_BYTES = 1024 * 1024
MAX_MANIFEST_BYTES = 128 * 1024
MAX_RECORDS = 10000
_LEX = re.compile(r'\s+|//[^\r\n]*|"((?:[^"\\]|\\.)*)"|([{}])|([^\s{}"]+)')


class MetadataError(ValueError):
    pass


def read_metadata(root, relative, source, *, limit=MAX_MANIFEST_BYTES):
    with open_readonly(root, relative) as stream:
        before = file_identity(stream)
        if before['size'] > limit:
            raise MetadataError('metadata_size_limit')
        raw = stream.read(limit + 1)
        if len(raw) > limit or file_identity(stream) != before:
            raise MetadataError('metadata_changed')
    return raw, ManifestEvidence(source, hashlib.sha256(raw).hexdigest(), len(raw))


def parse_vdf(raw):
    """Complete bounded KeyValues text parser, accepting both library formats."""
    if len(raw) > MAX_METADATA_BYTES:
        raise MetadataError('metadata_size_limit')
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeError:
        raise MetadataError('invalid_encoding') from None
    tokens, pos = [], 0
    while pos < len(text):
        match = _LEX.match(text, pos)
        if not match:
            raise MetadataError('invalid_vdf')
        pos = match.end()
        if match.group(1) is not None:
            value = re.sub(r'\\([\\"])', r'\1', match.group(1))
            tokens.append(('value', value))
        elif match.group(2):
            tokens.append((match.group(2), match.group(2)))
        elif match.group(3):
            tokens.append(('value', match.group(3)))
        if len(tokens) > 50000 or (tokens and len(tokens[-1][1]) > 4096):
            raise MetadataError('metadata_limit')
    offset = 0

    def block(depth=0, end=False):
        nonlocal offset
        if depth > 32:
            raise MetadataError('metadata_depth')
        result = {}
        while offset < len(tokens):
            kind, key = tokens[offset]
            offset += 1
            if kind == '}':
                if not end:
                    raise MetadataError('invalid_vdf')
                return result
            if kind != 'value' or offset == len(tokens):
                raise MetadataError('invalid_vdf')
            key = key.casefold()
            if key in result:
                raise MetadataError('duplicate_key')
            kind, value = tokens[offset]
            offset += 1
            if kind == '{':
                value = block(depth + 1, True)
            elif kind != 'value':
                raise MetadataError('invalid_vdf')
            result[key] = value
        if end:
            raise MetadataError('invalid_vdf')
        return result

    return block()


def parse_json(raw):
    if len(raw) > MAX_METADATA_BYTES:
        raise MetadataError('metadata_size_limit')

    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise MetadataError('duplicate_key')
            result[key] = value
        return result
    try:
        result = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=pairs,
                            parse_constant=lambda _: (_ for _ in ()).throw(MetadataError('invalid_json')))
    except (UnicodeError, ValueError, RecursionError):
        raise MetadataError('invalid_json') from None

    nodes = 0

    def validate(value, depth=0):
        nonlocal nodes
        nodes += 1
        if depth > 32 or nodes > 50000:
            raise MetadataError('metadata_limit')
        if isinstance(value, dict):
            for key, item in value.items():
                if len(key) > 4096:
                    raise MetadataError('metadata_limit')
                validate(item, depth + 1)
        elif isinstance(value, list):
            for item in value:
                validate(item, depth + 1)
        elif isinstance(value, str) and len(value) > 65536:
            raise MetadataError('metadata_limit')
    validate(result)
    return result


def scalar(value, *, maximum=4096, required=True):
    if (not isinstance(value, str) or len(value) > maximum
            or any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in value)):
        raise MetadataError('invalid_field')
    if required and not value.strip():
        raise MetadataError('invalid_field')
    return value


READ_ERRORS = (MetadataError, GameLibraryPathError, OSError, UnicodeError)
