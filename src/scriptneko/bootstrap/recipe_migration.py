"""Resumable adoption into storage V4 with canonical recipe definitions.

Caller holds the installation lease, before publishing services. Preflight the
entire catalog before the first write; publish the version marker last.
"""
from pathlib import Path

from scriptneko.adapters.recipe_storage import (
    STORAGE_VERSION, VERSION_FILE, MAX_FILES, MAX_FILE_BYTES, MAX_SCAN_BYTES,
    atomic_write, decode, digest, encoded, read_bytes, require_version,
    safe_path, scan_paths, validate_record,
)
from scriptneko.services.recipes import RecipeError, recipe_name, validate_content
from scriptneko.services.recipe_samples import MAX_SAMPLE_BYTES
from scriptneko.adapters.persistence.recipe_definitions import upgrade_recipe


def migrate_recipes(directory):
    directory = Path(directory)
    samples = directory / 'samples'
    safe_path(directory, directory)
    directory.mkdir(parents=True, exist_ok=True)
    marker = safe_path(directory / VERSION_FILE, directory)
    if marker.exists():
        version = read_bytes(marker, directory, 32)
        if version not in (b'2\n', b'3\n'):
            require_version(directory)
            return 0
    from scriptneko.adapters.persistence.json_recipe_schema import (HISTORY_FILE, MAX_HISTORY_BYTES, read_hash_history, recipe_hash)
    history = read_hash_history(directory)
    pending, names, budget, total = [], set(), MAX_SCAN_BYTES, 0
    for path in scan_paths(directory, MAX_FILES):
        raw = read_bytes(path, directory, min(MAX_FILE_BYTES, budget))
        budget -= len(raw)
        input_size = len(raw)
        data = decode(raw)
        if isinstance(data, dict) and set(data) == {'storage_version', 'record'}:
            if type(data['storage_version']) is not int or data['storage_version'] not in (1, 2, 3, STORAGE_VERSION):
                raise RecipeError('invalid', 'Unsupported recipe storage version')
            if data['storage_version'] == 1:
                if not isinstance(data['record'], dict):
                    raise RecipeError('invalid', 'Invalid recipe storage envelope')
                # Early V1 did not write creation history. Receipts and revisions
                # must remain byte-for-byte equivalent as JSON values.
                data = dict(storage_version=STORAGE_VERSION, record={'creations': []} | data['record'])
            if not isinstance(data['record'], dict):
                raise RecipeError('invalid', 'Invalid recipe storage envelope')
            if data['storage_version'] != STORAGE_VERSION:
                data = dict(storage_version=STORAGE_VERSION, record=data['record'])
        else:
            if not isinstance(data, dict):
                raise RecipeError('invalid', 'Recipe must be an object')
            name = recipe_name(data.get('name'))
            if 'sample_content' not in data:
                sidecar = safe_path(samples / (path.stem + '.sample'), samples)
                if sidecar.exists():
                    sample = read_bytes(sidecar, samples, min(MAX_SAMPLE_BYTES, budget))
                    budget -= len(sample)
                    input_size += len(sample)
                    try:
                        data['sample_content'] = sample.decode('utf-8')
                    except UnicodeError as error:
                        raise RecipeError('invalid', 'Recipe sample must be UTF-8') from error
            data = dict(storage_version=STORAGE_VERSION, record=dict(name=name,
                revision=digest(data), recipe=data, deleted=False, receipt=None, creations=[]))
        if data['record'].get('deleted') is False:
            original = data['record'].get('recipe')
            converted = upgrade_recipe(original)
            if isinstance(original, dict) and original.get('template_type') == 'json' and converted != original:
                # Retain hash adoption evidence before publishing any recipe.
                # A crash can leave a mixed catalog; the journal makes the next
                # DB migration independent of which files were already replaced.
                before = dict(original)
                before.setdefault('description', '')
                after = dict(converted)
                after.setdefault('description', '')
                for old in (original, before):
                    previous, current = recipe_hash(old), recipe_hash(after)
                    if previous in history and history[previous] != current:
                        raise RecipeError('invalid', 'Conflicting JSON recipe migration history')
                    history[previous] = current
            data['record']['recipe'] = converted
            validate_content(data['record']['recipe'])
        record = validate_record(data)
        if record['name'] in names:
            raise RecipeError('conflict', 'Duplicate recipe name; resolve duplicate files first')
        names.add(record['name'])
        content = encoded(data)
        total += len(content)
        if len(content) > MAX_FILE_BYTES or total > MAX_SCAN_BYTES:
            raise RecipeError('too_large', 'Migrated recipe catalog exceeds storage limits')
        if content != raw:
            pending.append((len(content) - input_size, path, content))
    if history:
        journal = safe_path(directory / HISTORY_FILE, directory)
        content = encoded(dict(version=1, hashes=history))
        if len(history) > 4000 or len(content) > MAX_HISTORY_BYTES:
            raise RecipeError('too_large', 'JSON recipe migration history exceeds its bounds')
        if not journal.exists() or read_bytes(journal, directory, MAX_SCAN_BYTES) != content:
            atomic_write(journal, content)
    # Shrink first so an interrupted mixed catalog remains within the read
    # budget even when conversion expands escaped samples in other files.
    for _, path, content in sorted(pending):
        atomic_write(path, content)
    atomic_write(marker, f'{STORAGE_VERSION}\n'.encode('ascii'))
    return len(pending)
