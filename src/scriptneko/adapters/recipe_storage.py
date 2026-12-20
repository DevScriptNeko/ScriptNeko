"""Current recipe storage encoding and bounded filesystem operations."""
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

from scriptneko.formats.contracts import FormatError
from scriptneko.services.recipes import RecipeError, recipe_name, validate_content

STORAGE_VERSION = 4
VERSION_FILE = '.recipe-store-version'
MAX_FILES = 1000
MAX_FILE_BYTES = 51 * 1024 * 1024
MAX_SCAN_BYTES = 64 * 1024 * 1024


def encoded(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def safe_path(path, root):
    if (root.is_symlink() or root.is_junction() or path.is_symlink() or path.is_junction()
            or not path.resolve().is_relative_to(root.resolve())):
        raise RecipeError('invalid', 'Recipe path escapes its directory')
    return path


def read_bytes(path, root, limit):
    safe_path(path, root)
    if path.stat().st_size > limit:
        raise RecipeError('too_large', 'Recipe storage limit exceeded')
    with path.open('rb') as stream:
        # A cap-sized read allocates that buffer even for tiny files on
        # Windows. Retain the extra-byte growth guard without allocating the
        # whole 51 MiB recipe limit for every catalog record.
        remaining, chunks = limit + 1, []
        while remaining:
            chunk = stream.read(min(64 * 1024, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        raw = b''.join(chunks)
    if len(raw) > limit:
        raise RecipeError('too_large', 'Recipe storage limit exceeded')
    return raw


def scan_paths(directory, limit=MAX_FILES):
    safe_path(directory, directory)
    paths = []
    with os.scandir(directory) as entries:
        for entry in entries:
            if entry.name.lower().endswith('.json'):
                paths.append(Path(entry.path))
                if len(paths) > limit:
                    raise RecipeError('too_large', 'Recipe catalog exceeds its file limit')
    return sorted(paths)


def decode(raw):
    def pairs(items):
        value = {}
        for key, item in items:
            if key in value:
                raise ValueError('Duplicate JSON key')
            value[key] = item
        return value

    def constant(value):
        raise ValueError('Non-finite JSON number')

    try:
        return json.loads(raw.decode('utf-8-sig'), object_pairs_hook=pairs, parse_constant=constant)
    except (ValueError, UnicodeError, RecursionError) as error:
        raise RecipeError('invalid', 'Invalid recipe JSON; repair offline before retrying') from error


def validate_record(data):
    try:
        if (not isinstance(data, dict) or set(data) != {'storage_version', 'record'}
                or type(data['storage_version']) is not int or data['storage_version'] != STORAGE_VERSION):
            raise ValueError()
        record = data['record']
        if not isinstance(record, dict) or set(record) != {'name', 'revision', 'deleted', 'recipe', 'receipt', 'creations'}:
            raise ValueError()
        name = recipe_name(record['name'])
        revision = record['revision']
        if (not isinstance(revision, str) or not re.fullmatch(r'[a-f0-9]{64}', revision)
                or type(record['deleted']) is not bool):
            raise ValueError()
        creations = record['creations']
        if (not isinstance(creations, list) or len(creations) > 1000
                or any(not isinstance(v, str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,128}', v) for v in creations)
                or len(set(creations)) != len(creations)):
            raise ValueError()
        receipt = record['receipt']
        if receipt is None:
            if record['deleted'] or creations:
                raise ValueError()
        elif (not isinstance(receipt, dict) or set(receipt) != {'operation_id', 'fingerprint'}
              or not all(isinstance(v, str) for v in receipt.values())
              or not re.fullmatch(r'[A-Za-z0-9_-]{16,128}', receipt['operation_id'])
              or not re.fullmatch(r'[a-f0-9]{64}', receipt['fingerprint'])):
            raise ValueError()
        if record['deleted']:
            if record['recipe'] is not None:
                raise ValueError()
        else:
            validate_content(record['recipe'])
            if record['recipe']['name'] != name:
                raise ValueError()
        return record
    except (ValueError, UnicodeError, KeyError, TypeError, RecursionError, FormatError) as error:
        if isinstance(error, RecipeError):
            raise
        raise RecipeError('invalid', 'Invalid recipe storage; repair offline before retrying') from error


def require_version(directory):
    path = safe_path(directory / VERSION_FILE, directory)
    if not path.exists() or read_bytes(path, directory, 32) != f'{STORAGE_VERSION}\n'.encode('ascii'):
        raise RecipeError('invalid', 'Recipe storage requires migration or has an unsupported version')


def atomic_write(path, content):
    # A process crash may leave this temporary file behind. Its suffix must
    # never make it look like a published recipe to the catalog scanner.
    descriptor, temporary = tempfile.mkstemp(prefix='.recipe-', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)
