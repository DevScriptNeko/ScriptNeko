"""Explicit V61 adoption of JSON mappings; dialogue and game bytes stay intact.

The catalog publishes a resumable hash journal before replacing definitions.
Only hashes that match that evidence are adopted. Unapplied import previews
and queue manifests retain their original fingerprints and require a new
preview when their recipe changes. Actual provider requests are never edited.
"""
from hashlib import sha256
import json
from pathlib import Path
import re

HISTORY_FILE = '.json-tree-migration'
MAX_HISTORY_BYTES = 1024 * 1024


def recipe_hash(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                             allow_nan=False).encode('utf-8')).hexdigest()


def read_hash_history(directory):
    from scriptneko.adapters.recipe_storage import safe_path, read_bytes, decode
    from scriptneko.services.recipes import RecipeError

    directory = Path(directory)
    journal = safe_path(directory / HISTORY_FILE, directory)
    if not journal.exists():
        return {}
    value = decode(read_bytes(journal, directory, MAX_HISTORY_BYTES))
    if (not isinstance(value, dict) or set(value) != {'version', 'hashes'}
            or type(value['version']) is not int or value['version'] != 1
            or not isinstance(value['hashes'], dict) or len(value['hashes']) > 4000
            or any(not isinstance(k, str) or not isinstance(v, str)
                   or not re.fullmatch('[a-f0-9]{64}', k)
                   or not re.fullmatch('[a-f0-9]{64}', v)
                   for k, v in value['hashes'].items())):
        raise RecipeError('invalid', 'Invalid JSON recipe migration journal')
    return value['hashes']


def upgrade_definition(value):
    """Convert only historical JSON definitions at a migration boundary."""
    from .recipe_definitions import upgrade_recipe
    if isinstance(value, dict) and value.get('template_type') == 'json':
        return upgrade_recipe(value)
    return value


def json_recipe_mappings(conn, projects_file):
    from .migrations import MigrationError
    from scriptneko.formats.contracts import FormatError

    try:
        hashes = read_hash_history(Path(projects_file).parent / 'game_templates') if projects_file else {}
        for row in conn.execute('SELECT id,snapshot FROM translation_jobs').fetchall():
            snapshot = json.loads(row['snapshot'])
            if not isinstance(snapshot, dict):
                raise ValueError('Job snapshot must be an object')
            original = snapshot.get('recipe')
            converted = upgrade_definition(original)
            if original == converted:
                continue
            hashes[recipe_hash(original)] = recipe_hash(converted)
            snapshot['recipe'] = converted
            conn.execute('UPDATE translation_jobs SET snapshot=? WHERE id=?',
                         (json.dumps(snapshot, ensure_ascii=False, allow_nan=False), row['id']))
        for row in conn.execute('SELECT id,recipe FROM export_artifacts').fetchall():
            original = json.loads(row['recipe'])
            converted = upgrade_definition(original)
            if original == converted:
                continue
            hashes[recipe_hash(original)] = recipe_hash(converted)
            conn.execute('UPDATE export_artifacts SET recipe=? WHERE id=?',
                         (json.dumps(converted, ensure_ascii=False, allow_nan=False), row['id']))
        for old, new in hashes.items():
            conn.execute('UPDATE document_baselines SET recipe_hash=? WHERE recipe_hash=?', (new, old))
        for row in conn.execute('SELECT project_id,file_key,payload FROM translation_baselines').fetchall():
            payload = json.loads(row['payload'])
            if not isinstance(payload, dict):
                raise ValueError('Translation baseline must be an object')
            old = payload.get('recipe_hash')
            if old not in hashes:
                continue
            payload['recipe_hash'] = hashes[old]
            conn.execute('UPDATE translation_baselines SET payload=? WHERE project_id=? AND file_key=?',
                         (json.dumps(payload, ensure_ascii=False, allow_nan=False), row['project_id'], row['file_key']))
    except (ValueError, TypeError, KeyError, FormatError) as error:
        raise MigrationError('Invalid JSON recipe migration evidence; repair before retrying V61') from error
