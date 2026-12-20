"""Canonical character identity and portable project-context validation."""
from collections import Counter
from copy import deepcopy
import json
import re
from uuid import NAMESPACE_URL, uuid5

from .projects import ProjectError

CHARACTER_FIELDS = {'id', 'name', 'gender', 'desc', 'aliases', 'speakers', 'external_refs'}


def text(value, maximum=100000):
    if not isinstance(value, str) or len(value) > maximum:
        raise ProjectError('invalid', 'Invalid character text')
    try:
        value.encode('utf-8')
    except UnicodeError as error:
        raise ProjectError('invalid', 'Character text must be Unicode') from error
    return value


def identity(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-f0-9]{32}', value):
        raise ProjectError('invalid', 'Character ID must contain 32 lowercase hex digits')
    return value


def validate_characters(rows):
    if not isinstance(rows, list) or len(rows) > 10000:
        raise ProjectError('invalid', 'Characters must contain at most 10000 rows')
    ids, speakers, references = set(), set(), set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != CHARACTER_FIELDS:
            raise ProjectError('invalid', 'Expected canonical character fields')
        cid = identity(row['id'])
        if cid in ids:
            raise ProjectError('invalid', 'Character IDs must be unique')
        ids.add(cid)
        text(row['name'])
        if not isinstance(row['gender'], str) or row['gender'] not in {'M', 'F', 'N'}:
            raise ProjectError('invalid', 'Character needs an M/F/N grammar hint')
        text(row['desc'])
        for key in ('aliases', 'speakers'):
            values = row[key]
            if not isinstance(values, list) or len(values) > 1000:
                raise ProjectError('invalid', 'Character mappings must contain at most 1000 values')
            for value in values:
                text(value, 512)
            if (key == 'aliases' and any(not value.strip() for value in values)) or len(set(values)) != len(values):
                raise ProjectError('invalid', 'Mappings must be unique; aliases must be nonempty')
        for name in row['speakers']:
            if name in speakers:
                raise ProjectError('invalid', 'A source speaker can belong to only one character')
            speakers.add(name)
        refs = row['external_refs']
        if not isinstance(refs, list) or len(refs) > 100:
            raise ProjectError('invalid', 'Too many external character references')
        for reference in refs:
            if not isinstance(reference, dict) or set(reference) != {'namespace', 'id'}:
                raise ProjectError('invalid', 'External reference needs namespace and ID')
            namespace, external = text(reference['namespace'], 64), text(reference['id'], 256)
            if not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', namespace) or not external.strip():
                raise ProjectError('invalid', 'Invalid external character identity')
            key = (namespace, external)
            if key in references:
                raise ProjectError('invalid', 'An external reference can belong to only one character')
            references.add(key)
    if len(json.dumps(rows, ensure_ascii=False).encode()) > 4 * 1024 * 1024:
        raise ProjectError('too_large', 'Characters exceed 4 MiB')


def upgrade_characters(project_id, rows):
    """Migration only: preserve every historical row, including duplicate names."""
    if not isinstance(rows, list):
        raise ProjectError('invalid', 'Historical characters must be a list')
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'name', 'gender', 'desc'}:
            raise ProjectError('invalid', 'Invalid historical character')
        text(row['name'])
    counts = Counter(row['name'] for row in rows)
    result = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or set(row) != {'name', 'gender', 'desc'}:
            raise ProjectError('invalid', 'Invalid historical character')
        name = text(row['name'])
        result.append(deepcopy(row) | dict(
            id=uuid5(NAMESPACE_URL, json.dumps(['character', project_id, index, row], sort_keys=True)).hex,
            aliases=[], speakers=[name] if counts[name] == 1 and len(name) <= 512 else [], external_refs=[]))
    validate_characters(result)
    return result


def source_character_id(project_id, namespace, source_id):
    return uuid5(NAMESPACE_URL, json.dumps(['character-source', project_id, namespace, source_id])).hex


def mapped_character(rows, speaker):
    return next((row for row in rows if speaker in row['speakers']), None)
