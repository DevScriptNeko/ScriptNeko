"""Explicit adoption of historical recipe definitions and V22 job snapshots."""
from copy import deepcopy
import json

from scriptneko.formats.contracts import FormatError
from scriptneko.formats.recipes import RECIPE_VERSION, validate_recipe


def upgrade_recipe(value):
    if not isinstance(value, dict):
        raise FormatError('recipe', 'Recipe must be an object')
    version = value.get('schema_version', 1)
    if type(version) is not int or version not in (1, RECIPE_VERSION):
        raise FormatError('version', 'Unsupported recipe schema_version')
    recipe = deepcopy(value)
    if version == 1:
        config = recipe.get('config')
        if not isinstance(config, dict):
            raise FormatError('recipe', 'config must be an object')
        if recipe.get('template_type') == 'xml':
            for current, old in (('id_source', 'id_attribute'), ('source_path', 'source_tag_path')):
                # Preserve the previous parser's nonempty-selector precedence.
                config[current] = config.get(current) or config.get(old)
                config.pop(old, None)
        elif recipe.get('template_type') == 'csv':
            config.setdefault('gender_column', 1)
        recipe['schema_version'] = RECIPE_VERSION
    if recipe.get('template_type') == 'json' and 'mapping' not in recipe.get('config', {}):
        from scriptneko.formats.json_mapping import upgrade_flat_json_config
        recipe['config'] = upgrade_flat_json_config(recipe['config'])
    validated = validate_recipe(recipe)
    return validated if recipe.get('template_type') == 'json' else recipe


def recipe_definitions(conn, projects_file):
    from .migrations import MigrationError

    for row in conn.execute('SELECT id,snapshot FROM translation_jobs'):
        try:
            snapshot = json.loads(row['snapshot'])
            if not isinstance(snapshot, dict):
                raise ValueError('Job snapshot must be an object')
            # Retention may already have compacted the recipe out of a terminal job.
            if 'recipe' not in snapshot:
                continue
            converted = upgrade_recipe(snapshot['recipe'])
            if converted == snapshot['recipe']:
                continue
            snapshot['recipe'] = converted
            conn.execute('UPDATE translation_jobs SET snapshot=? WHERE id=?',
                         (json.dumps(snapshot, ensure_ascii=False, allow_nan=False), row['id']))
        except (ValueError, TypeError, FormatError) as error:
            raise MigrationError(f'Invalid recipe snapshot in job {row["id"]}; repair before retrying V22') from error
