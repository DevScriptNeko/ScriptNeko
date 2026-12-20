"""Explicit project context import. Normal services never read historical sources."""
from copy import deepcopy
import csv
from hashlib import sha256
import io
import json
import re
from types import SimpleNamespace

from scriptneko.languages import LanguagePair, locale
from scriptneko.paths import within
from scriptneko.services.glossary import Glossary, validate_terms, validate_state, bundle
from scriptneko.services.project_configuration import configuration, validate_content
from scriptneko.services.projects import ProjectError
from scriptneko.services.characters import upgrade_characters

LIMIT = 4 * 1024 * 1024
TOTAL_LIMIT = 64 * 1024 * 1024


class ContextInputError(ValueError):
    def __init__(self, field, reason):
        self.field, self.reason = field, reason
        super().__init__('Invalid historical project context')


def checked(field, operation, *args):
    try:
        return operation(*args)
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as error:
        raise ContextInputError(field, type(error).__name__) from error


def pair_from_filename(name):
    if name.casefold() == 'glossary.csv':
        return LanguagePair()
    match = re.fullmatch(r'glossary\.([^.]+)\.([^.]+)\.csv', name, re.I)
    if not match:
        raise ValueError('Invalid glossary filename')
    return LanguagePair(locale(match[1]), locale(match[2]))


def bounded_bytes(path):
    with path.open('rb') as stream:
        return stream.read(LIMIT + 1)


def files(directory):
    result = {}
    size = 0
    if not directory.exists():
        return result
    for path in directory.iterdir():
        name = path.name.casefold()
        if name not in {'prompt.txt', 'characters.csv', 'glossary.csv'} and not (name.startswith('glossary.') and name.endswith('.csv')):
            continue
        path = checked(name, within, directory, path.name)
        if name in result:
            raise ContextInputError(name, 'filename_collision')
        raw = checked(name, bounded_bytes, path)
        size += len(raw)
        if len(result) >= 256 or size > TOTAL_LIMIT:
            raise ContextInputError('files', 'context_inventory_limit')
        result[name] = (path.name, raw)
    return result


def text(raw):
    if len(raw) > LIMIT:
        raise ValueError('Configuration exceeds 4 MiB')
    return raw.decode('utf-8-sig')


def rows(raw):
    values = [row for row in csv.reader(io.StringIO(text(raw), newline=''), strict=True) if row]
    if any(len(row) != 2 for row in values):
        raise ValueError('CSV requires exactly two columns')
    return values


def character(name, description):
    description = description.strip()
    gender = 'N'
    for code in ('M', 'F'):
        if re.match(f'^{code}[.,]?$', description, re.I) or re.search(f'Gender:\\s*{code}', description, re.I):
            gender = code
            break
    else:
        if re.search(r'\bfemale\b', description, re.I):
            gender = 'F'
        elif re.search(r'\bmale\b', description, re.I):
            gender = 'M'
    return dict(name=name, gender=gender, desc=re.sub(r'^Gender:\s*[MFNmfn][.,]?\s*', '', description).strip())


def seed_terms(seed):
    if not isinstance(seed, list) or any(not isinstance(row, dict) or set(row) != {'term', 'trans'}
                                        or any(not isinstance(value, str) for value in row.values()) for row in seed):
        raise ValueError('Invalid glossary seed')
    names = [row['term'] for row in seed]
    if len(set(names)) != len(names) or any(not name.strip() for name in names):
        raise ValueError('Duplicate or empty glossary term')
    return seed


def mapped_pairs(values):
    if not isinstance(values, dict):
        raise ValueError('Invalid glossary pairs')
    result = {}
    for name, value in values.items():
        pair = pair_from_filename(name)
        if pair.key in result:
            raise ValueError('Glossary locale collision')
        result[pair.key] = (pair, value)
    return result


def convert(project, inputs, database):
    old_config = project.metadata.get('_configuration')
    old_glossaries = project.metadata.get('_glossaries')
    if '_configuration' in project.metadata:
        if not isinstance(old_config, dict) or type(old_config.get('version')) is not int or old_config['version'] != 1:
            raise ContextInputError('_configuration.version', 'unsupported_version')
        prompt, characters = old_config['prompt'], old_config['characters']
        seeds = checked('_configuration.glossaries', mapped_pairs, old_config['glossaries'])
    else:
        prompt = checked('prompt.txt', text, inputs['prompt.txt'][1]) if 'prompt.txt' in inputs else ''
        characters = [character(*row) for row in checked('characters.csv', rows, inputs['characters.csv'][1])] if 'characters.csv' in inputs else []
        seeds = {}
    characters = checked('characters', upgrade_characters, project.id, characters)
    checked('_configuration', validate_content, dict(prompt=prompt, characters=characters, story_context='', glossary=[], prompt_mode='default'))
    if '_glossaries' in project.metadata:
        if not isinstance(old_glossaries, dict) or type(old_glossaries.get('version')) is not int or old_glossaries['version'] != 1:
            raise ContextInputError('_glossaries.version', 'unsupported_version')
        saved = checked('_glossaries.pairs', mapped_pairs, old_glossaries['pairs'])
    else:
        saved = {}
    csv_pairs = mapped_pairs({name: raw for name, (_, raw) in inputs.items() if name.startswith('glossary')})
    pairs = {pair.key: pair for pair, _ in [*saved.values(), *seeds.values(), *csv_pairs.values()]}
    by_pair = {}
    for row in database:
        pair = LanguagePair(locale(row['source_locale']), locale(row['target_locale']))
        pairs[pair.key] = pair
        by_pair.setdefault(pair.key, []).append(row)
    current = LanguagePair.from_metadata(project.metadata)
    pairs[current.key] = current
    result = {}
    for key, pair in pairs.items():
        if key in saved:
            value = saved[key][1]
            if not isinstance(value, dict) or not isinstance(value.get('sources'), dict) or not isinstance(value.get('conflicts'), list):
                raise ValueError('Invalid saved glossary')
            result[key] = dict(terms=deepcopy(value['terms']), conflicts=deepcopy(value['conflicts']))
            checked('_glossaries.' + key, validate_state, result[key])
            continue
        seed = (seeds[key][1] if key in seeds else
                [dict(term=row[0], trans=row[1]) for row in checked('glossary.' + key, rows, csv_pairs[key][1])] if key in csv_pairs else [])
        checked('glossary.' + key, seed_terms, seed)
        terms, conflicts = {}, []
        for row in by_pair.get(key, []):
            if row['term'] in terms:
                raise ValueError('Duplicate normalized glossary term')
            terms[row['term']] = dict(id=Glossary.identity(project, pair, row['term']), term=row['term'],
                                      translation=row['translation'] or '', notes=row['notes'] or '')
        for row in seed:
            before = terms.get(row['term'])
            if before and before['translation'] != row['trans']:
                conflicts.append(dict(term=row['term'], previous=before['translation'], selected=row['trans']))
            terms[row['term']] = dict(id=Glossary.identity(project, pair, row['term']), term=row['term'],
                                      translation=row['trans'], notes=before['notes'] if before else '')
        checked('glossary.' + key, validate_terms, list(terms.values()))
        result[key] = dict(terms=list(terms.values()), conflicts=conflicts)
    return dict(prompt_mode='custom' if prompt.strip() else 'default',
                _configuration=dict(version=3, prompt=prompt, characters=characters, story_context=''),
                _glossaries=dict(version=2, pairs=result))


def import_project(work, root, project, *, archive=None):
    """Archive failures too. Callers choose whether to commit them or abort upload."""
    metadata = deepcopy(project.metadata)
    if archive is not None:
        metadata.pop('_configuration', None)
        metadata.pop('_glossaries', None)
    model = SimpleNamespace(id=project.id, folder=project.folder, metadata=metadata)
    database = [] if archive is not None else [dict(row) for row in work.connection.execute(
        'SELECT * FROM translator_glossary WHERE project_folder=? ORDER BY id', (project.folder,))]
    evidence = dict(configuration=metadata.get('_configuration'), glossaries=metadata.get('_glossaries'),
                    database=database, files={})
    try:
        directory = archive if archive is not None else within(root, project.folder)
        inputs = files(directory)
        evidence['files'] = {name: dict(path=actual, read_sha256=sha256(raw).hexdigest(), oversized=len(raw) > LIMIT)
                             for name, (actual, raw) in inputs.items()}
        values = convert(model, inputs, database)
        if files(directory) != inputs:
            raise RuntimeError('Context files changed during adoption; stop external writers')
        issues = []
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as error:
        # Diagnostics are bounded and do not expose text from private content.
        issues = [dict(code='invalid_context', field=getattr(error, 'field', 'project_context'),
                       reason=getattr(error, 'reason', type(error).__name__))]
        values = None
    work.connection.execute('INSERT INTO context_import_attempts(project_id,evidence,issues) VALUES (?,?,?)',
                            (project.id, json.dumps(evidence), json.dumps(issues)))
    if values is not None:
        work.projects.patch(project.id, values)
    elif archive is not None:
        raise ProjectError('invalid', 'Archive project context is invalid; check prompt/character/glossary files')
    return issues


def is_current(project):
    try:
        configuration(project)
        for state in bundle(project)['pairs'].values():
            validate_state(state)
    except ProjectError:
        return False
    return True


def migrate_context(work_factory, root):
    with work_factory(write=True) as work:
        if work.connection.execute('SELECT completed FROM context_adoption WHERE version=1').fetchone()[0]:
            return
        projects = work.projects.list(None, -1, 0)[0]
        for project in projects:
            if is_current(project):
                continue
            import_project(work, root, project)
        work.connection.execute('UPDATE context_adoption SET completed=1')
        work.commit()
