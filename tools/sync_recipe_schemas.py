"""Generate self-contained OpenAPI recipe schemas from the canonical contract.

Run without arguments to regenerate, or --check in validation. Local acyclic
$defs are inlined so both standalone schema consumers and OpenAPI resolvers
can validate the same mapping without fetching external documents.
"""
from copy import deepcopy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def inline(value, definitions):
    if isinstance(value, list):
        return [inline(item, definitions) for item in value]
    if not isinstance(value, dict):
        return value
    if '$ref' in value:
        reference = value['$ref']
        if not reference.startswith('#/$defs/'):
            raise ValueError('Only canonical local definitions can be inlined')
        return inline(deepcopy(definitions[reference.removeprefix('#/$defs/')]), definitions)
    return {key:inline(item, definitions) for key,item in value.items() if key != '$defs'}


def main():
    canonical = json.loads((ROOT / 'schemas/format-recipe.schema.json').read_text(encoding='utf-8'))
    schema = inline(canonical, canonical['$defs'])
    pending = []
    for filename in ('recipes.openapi.json', 'recipe-previews.openapi.json'):
        path = ROOT / 'schemas' / filename
        document = json.loads(path.read_text(encoding='utf-8'))
        if filename == 'recipes.openapi.json':
            previous = document['components']['schemas']['Recipe']
            document['components']['schemas']['Recipe'] = deepcopy(schema)
            expected = document['components']['schemas']['Recipe']
        else:
            media = document['paths']['/api/v1/recipes/preview']['post']['requestBody']['content']['application/json']
            previous = media['schema']
            expected = deepcopy(schema)
            expected['$id'] = 'urn:scriptneko:recipe-preview:v2'
            expected['required'].append('sample_content')
            expected['properties']['sample_content']['type'] = 'string'
            media['schema'] = expected
        if previous != expected:
            pending.append(filename)
            if '--check' not in sys.argv:
                path.write_text(json.dumps(document, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    if pending and '--check' in sys.argv:
        raise SystemExit('Recipe schema copies need regeneration: ' + ', '.join(pending))
    print('Recipe schema copies match the canonical contract.' if not pending else 'Updated: ' + ', '.join(pending))


if __name__ == '__main__':
    main()
