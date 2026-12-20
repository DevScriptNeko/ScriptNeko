"""Build the bundled language catalogue from an offline CC0 IANA JSON snapshot.

Inputs: language-subtag-registry/data/json/{registry,meta}.json.
No dependency or runtime network access is required. See docs/development/LANGUAGES.md.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
SOURCE = 'https://github.com/mattcg/language-subtag-registry'
VARIANTS = {
    'en-US': 'English (United States)', 'en-GB': 'English (United Kingdom)',
    'en-AU': 'English (Australia)', 'en-CA': 'English (Canada)',
    'es-ES': 'Spanish (Spain)', 'es-419': 'Spanish (Latin America)',
    'es-MX': 'Spanish (Mexico)', 'pt-BR': 'Portuguese (Brazil)',
    'pt-PT': 'Portuguese (Portugal)', 'fr-FR': 'French (France)',
    'fr-CA': 'French (Canada)', 'de-DE': 'German (Germany)',
    'de-AT': 'German (Austria)', 'de-CH': 'German (Switzerland)',
    'zh-Hans': 'Chinese (Simplified)', 'zh-Hant': 'Chinese (Traditional)',
    'zh-CN': 'Chinese (China)', 'zh-TW': 'Chinese (Taiwan)',
    'zh-HK': 'Chinese (Hong Kong)', 'sr-Cyrl': 'Serbian (Cyrillic)',
    'sr-Latn': 'Serbian (Latin)', 'az-Latn': 'Azerbaijani (Latin)',
    'az-Cyrl': 'Azerbaijani (Cyrillic)', 'uz-Latn': 'Uzbek (Latin)',
    'uz-Cyrl': 'Uzbek (Cyrillic)', 'pa-Guru': 'Punjabi (Gurmukhi)',
    'pa-Arab': 'Punjabi (Arabic)',
}


def compile_catalog(records, metadata, digest):
    if not isinstance(records, list) or not isinstance(metadata, dict):
        raise ValueError('Expected registry list and metadata object')
    date = metadata.get('File-Date')
    if not isinstance(date, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', date):
        raise ValueError('Registry date is required')
    languages = {}
    for record in records:
        if record.get('Type') != 'language' or record.get('Deprecated') or record.get('Scope') == 'collection':
            continue
        tag = record.get('Subtag', '')
        if tag in {'und', 'mul', 'zxx'} or not re.fullmatch(r'[a-z]{2,8}', tag):
            continue
        descriptions = record.get('Description', [])
        if (not isinstance(descriptions, list) or not descriptions
                or any(not isinstance(text, str) or not text.strip() or len(text) > 1024 for text in descriptions)
                or tag in languages):
            raise ValueError('Invalid or duplicate registry language')
        languages[tag] = {'tag': tag, 'name': descriptions[0], 'aliases': descriptions[1:]}
    for record in records:
        target = record.get('Preferred-Value')
        if record.get('Type') == 'language' and record.get('Deprecated') and target in languages:
            languages[target]['aliases'].extend([record['Subtag'], *record.get('Description', [])])
    for tag, name in VARIANTS.items():
        if tag.split('-')[0] not in languages:
            raise ValueError('Unknown variant language')
        languages[tag] = {'tag': tag, 'name': name, 'aliases': []}
    for entry in languages.values():
        entry['aliases'] = list(dict.fromkeys(text for text in entry['aliases'] if text != entry['name']))
    if not {'en', 'pl', 'ja', 'ko', 'zh', 'ar'}.issubset(languages) or len(languages) < 7000:
        raise ValueError('Incomplete catalogue')
    return {'version': 1, 'source': SOURCE, 'license': 'CC0-1.0',
            'registry_date': date, 'registry_sha256': digest,
            'languages': sorted(languages.values(), key=lambda row: (row['name'].casefold(), row['tag']))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--registry', required=True, type=Path)
    parser.add_argument('--metadata', required=True, type=Path)
    parser.add_argument('--output', type=Path, default=ROOT / 'static/data/translation-languages.json')
    args = parser.parse_args()
    raw = args.registry.read_bytes()
    catalog = compile_catalog(json.loads(raw), json.loads(args.metadata.read_text(encoding='utf-8')), sha256(raw).hexdigest())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(catalog, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8')
    print(json.dumps({'languages': len(catalog['languages']), 'registry_date': catalog['registry_date']}))


if __name__ == '__main__':
    main()
