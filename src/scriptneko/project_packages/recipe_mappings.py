"""Explicit adoption of JSON recipes from project archives older than V61."""
from hashlib import sha256
import json

def recipe_hash(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode('utf-8')).hexdigest()


def adopt_sections(recipes, sections):
    """Upgrade an old project archive after its raw checksums are verified."""
    hashes = {}
    if not isinstance(recipes, dict):
        raise ValueError('Recipe catalog must be an object')
    for name, original in list(recipes.items()):
        converted = original
        if isinstance(original, dict) and original.get('template_type') == 'json':
            from scriptneko.formats.json_mapping import upgrade_flat_json_config
            from scriptneko.formats.recipes import validate_recipe
            converted = dict(original)
            if 'mapping' not in converted.get('config', {}):
                converted['config'] = upgrade_flat_json_config(converted['config'])
            converted = validate_recipe(converted)
        if original != converted:
            before = dict(original)
            before.setdefault('description', '')
            for previous in (original, before):
                hashes[recipe_hash(previous)] = recipe_hash(converted)
            recipes[name] = converted
    for row in sections.get('document_baselines', []):
        row['recipe_hash'] = hashes.get(row['recipe_hash'], row['recipe_hash'])
    for row in sections.get('translation_baselines', []):
        payload = json.loads(row['payload']) if isinstance(row['payload'], str) else row['payload']
        if not isinstance(payload, dict):
            raise ValueError('Translation baseline must be an object')
        if payload.get('recipe_hash') in hashes:
            payload['recipe_hash'] = hashes[payload['recipe_hash']]
            row['payload'] = payload

