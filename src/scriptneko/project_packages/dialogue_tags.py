"""Closed tag graph codec; receipts and mutation authority are never portable."""
import math

from scriptneko.services.dialogue_tags import COLORS, MAX_CATALOG, identity, text
from .archive import PackageError

TABLES = frozenset({'dialogue_tags', 'dialogue_tag_states', 'dialogue_entry_tags', 'dialogue_tag_history'})
MAX_REVISION = 9007199254740991


def invalid():
    raise PackageError('invalid', 'Invalid portable dialogue tags')


def validate_sections(sections, source):
    if len(sections.get('dialogue_tags', [])) > MAX_CATALOG:
        invalid()
    tags, names = {}, set()
    for row in sections.get('dialogue_tags', []):
        try:
            identity(row['id'])
            name = text(row['name'], required=True)
        except ValueError:
            invalid()
        if (row['project_id'] != source['project_id'] or row['name'] != name
                or row['name_key'] != name.casefold() or row['name_key'] in names
                or row['color'] not in COLORS or not 0 <= row['revision'] <= MAX_REVISION):
            invalid()
        names.add(row['name_key'])
        tags[row['id']] = row
    entries = {row['id']: row for row in sections['translator_editor_entries']}
    states = {row['entry_id']: row['revision'] for row in sections.get('dialogue_tag_states', [])}
    if any(key not in entries or not 0 <= revision <= MAX_REVISION for key, revision in states.items()):
        invalid()
    associations = set()
    for row in sections.get('dialogue_entry_tags', []):
        try:
            identity(row['id'])
        except ValueError:
            invalid()
        pair = (row['entry_id'], row['tag_id'])
        if (row['entry_id'] not in entries or row['tag_id'] not in tags
                or row['entry_id'] not in states or pair in associations
                or row['source'] not in {'browser', 'mcp', 'ai'}):
            invalid()
        associations.add(pair)
    if any(sum(entry == key for entry, _ in associations) > 20 for key in states):
        invalid()
    for row in sections.get('dialogue_tag_history', []):
        try:
            identity(row['id'])
        except ValueError:
            invalid()
        if (row['project_id'] != source['project_id'] or row['entry_id'] not in entries
                or entries[row['entry_id']]['document_id'] != row['document_id']
                or row['entry_id'] not in states or not 0 < row['revision'] <= states[row['entry_id']]
                or row['source'] not in {'browser', 'mcp', 'ai'}):
            invalid()
        for key in ('before_tags', 'after_tags'):
            value = row[key]
            if (type(value) is not list or len(value) > 20 or any(type(item) is not str for item in value)
                    or len(set(value)) != len(value) or any(item not in tags for item in value)):
                invalid()
    for table in TABLES:
        for row in sections.get(table, []):
            for key in ('created_at', 'updated_at'):
                if key in row and (not math.isfinite(row[key]) or row[key] < 0):
                    invalid()


def remap_json(table, field, value, maps):
    if table == 'dialogue_tag_history' and field in {'before_tags', 'after_tags'}:
        return [maps['dialogue_tags'][item] for item in value]
    return value
