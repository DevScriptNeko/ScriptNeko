"""Explicit offline workspace 1 adoption; the runtime has one current reader.

Original operations and deliveries are retained. A new immutable baseline is
reinspected using the original upload intent, then published under a new ID.
Only its project binding changes, in one SQLite transaction under the host lease.
No application, provider worker, schema migration or game runtime is started.
"""
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import sqlite3
from time import time

from scriptneko.adapters.integrity_json import read_evidence
from scriptneko.game_assets.context import NativePackageContext, native_context_to_dict
from scriptneko.game_assets.import_scope import ALL_IMPORT_KINDS
from scriptneko.game_assets.contracts import profile_from_dict, profile_to_dict
from scriptneko.game_assets.workspace import (create_workspace, load_workspace,
                                             validate_workspace_manifest)
from scriptneko.paths import within
from .locking import DataDirectoryLock
from .publication import rename_new_directory, replace_file

MAX_METADATA = 64 * 1024**2
MAX_TREE_FILES = 200000
MAX_TREE_BYTES = 64 * 1024**3
_ID = re.compile(r'[a-f0-9]{32}\Z')
_HASH = re.compile(r'[a-f0-9]{64}\Z')
_CHUNK = 1024 * 1024
_PROJECT_PUBLIC_FIELDS = {'id', 'folder', 'name', 'status', 'engine', 'download_allow_user',
                          'source_locale', 'target_locale', 'prompt_mode', 'templates', 'cover'}
_JOURNAL_FIELDS = {'version', 'operation_id', 'project_id', 'old_import_id', 'state',
                   'created_at', 'old_metadata_sha256', 'new_metadata_sha256',
                   'native_context', 'old_evidence', 'old_database_sha256', 'new_tree'}


class NativeContextMigrationError(ValueError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def _require(condition, message, code='reimport'):
    if not condition:
        raise NativeContextMigrationError(code, message)


def _id(value):
    _require(type(value) is str and _ID.fullmatch(value), 'Canonical operation and project IDs are required', 'invalid')
    return value


def _root(directory):
    root = Path(directory).absolute()
    _require(root.is_dir() and not root.is_symlink() and not root.is_junction(),
             'Use an existing, unlinked stopped data directory', 'invalid')
    _require(within(root, 'translator.db').is_file(), 'Initialized database is required', 'invalid')
    return root


def _json(raw):
    _require(type(raw) is bytes and len(raw) <= MAX_METADATA, 'Migration metadata exceeds its budget', 'limit')
    try:
        return read_evidence(raw.decode('utf-8'))
    except (ValueError, UnicodeError, RecursionError) as error:
        raise NativeContextMigrationError('invalid', 'Migration evidence must be unambiguous UTF-8 JSON') from error


def _read(path):
    _require(path.is_file(), 'Required native evidence is missing')
    with path.open('rb') as stream:
        raw = stream.read(MAX_METADATA + 1)
    return _json(raw), raw


def _encoded(value):
    raw = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')
    _require(len(raw) <= MAX_METADATA, 'Migration metadata exceeds its budget', 'limit')
    return raw


def _atomic(path, value):
    raw = _encoded(value)
    temporary = path.with_name(path.name + '.pending')
    _require(not temporary.is_symlink() and not temporary.is_junction(), 'Migration publication is linked', 'conflict')
    with temporary.open('wb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    replace_file(temporary, path)


def _fingerprint(path, maximum=MAX_TREE_BYTES):
    _require(path.is_file(), 'A retained native evidence file is missing', 'conflict')
    digest, size = sha256(), 0
    with path.open('rb') as stream:
        while raw := stream.read(_CHUNK):
            size += len(raw)
            _require(size <= maximum, 'Native evidence exceeds the migration budget', 'limit')
            digest.update(raw)
    return {'size': size, 'sha256': digest.hexdigest()}


def _matches(path, expected):
    return (path.is_file() and path.stat().st_size == expected['size']
            and _fingerprint(path, expected['size']) == expected)


def _tree(directory, expected=None):
    result, size = {}, 0
    for current, directories, files in os.walk(directory, followlinks=False):
        for name in directories + files:
            relative = (Path(current) / name).relative_to(directory).as_posix()
            path = within(directory, relative)
            if name not in files:
                continue
            _require(len(result) < MAX_TREE_FILES, 'Native baseline exceeds the file budget', 'limit')
            if expected is not None:
                _require(relative in expected and path.stat().st_size == expected[relative]['size'],
                         'Published native file inventory changed', 'conflict')
            result[relative] = _fingerprint(path, expected[relative]['size'] if expected else MAX_TREE_BYTES)
            size += result[relative]['size']
            _require(size <= MAX_TREE_BYTES, 'Native baseline exceeds the byte budget', 'limit')
    return result


def _connection(root):
    conn = sqlite3.connect(within(root, 'translator.db').as_uri() + '?mode=rw', uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    conn.execute('PRAGMA synchronous=FULL')
    return conn


def _project(conn, identity):
    row = conn.execute('SELECT id,folder,metadata FROM projects WHERE id=?', (identity,)).fetchone()
    _require(row is not None and type(row['metadata']) is str, 'An active project is required')
    metadata = _json(row['metadata'].encode('utf-8'))
    _require(type(metadata) is dict, 'Project metadata is invalid')
    return dict(row), metadata


def _pair(values):
    _require(type(values) is dict and 'source_locale' in values and 'target_locale' in values,
             'Original canonical language intent is missing; reimport native files')
    try:
        return NativePackageContext(values['source_locale'], values['target_locale'])
    except ValueError as error:
        raise NativeContextMigrationError('reimport', 'Original canonical language intent is invalid') from error


def _publication(root, conn, row, metadata, manifest, publication):
    _require(type(publication) is dict and set(publication) == {'documents', 'images'}
             and all(type(publication[k]) is dict for k in publication), 'Native publication evidence is invalid')
    documents = {a['document_path']: a for a in manifest['assets'] if a['kind'] == 'dialogue'}
    frames = {f['image_path']: f for a in manifest['assets'] if a['kind'] == 'image' for f in a['frames']}
    _require(set(publication['documents']) == set(documents) and set(publication['images']) == set(frames),
             'Native publication differs from the original asset inventory')
    evidence, used = {}, set()
    for path, asset in documents.items():
        key = publication['documents'][path]
        _require(type(key) is str and key not in used, 'Native document publication is ambiguous')
        used.add(key)
        file = within(root, 'projects', row['folder'], key)
        expected = {'size': asset['native_size'], 'sha256': asset['native_sha256']}
        _require(_matches(file, expected), 'Published native scenario differs from its original baseline')
        baseline = conn.execute('''SELECT b.source_hash FROM document_baselines b JOIN documents d
            ON d.id=b.document_id WHERE d.project_id=? AND d.file_key=?''', (row['id'], key)).fetchone()
        _require(baseline is not None and baseline['source_hash'] == asset['native_sha256'],
                 'Published native scenario has no matching database baseline')
        evidence[file.relative_to(root).as_posix()] = expected
    graphics = set()
    for path, frame in frames.items():
        link = publication['images'][path]
        _require(type(link) is dict and set(link) == {'graphic_id', 'source_version_id'}
                 and all(type(v) is str and _ID.fullmatch(v) for v in link.values())
                 and link['graphic_id'] not in graphics, 'Native image publication is ambiguous')
        graphics.add(link['graphic_id'])
        source = conn.execute('''SELECT v.kind,v.locale,v.sha256,v.width,v.height,b.content
            FROM project_graphics g JOIN project_graphic_versions v
              ON v.project_id=g.project_id AND v.graphic_id=g.id
            JOIN project_graphic_blobs b ON b.project_id=v.project_id AND b.id=v.blob_id
            WHERE g.project_id=? AND g.id=? AND v.id=?
              AND typeof(b.content)='blob' AND length(b.content)<=33554432''',
            (row['id'], link['graphic_id'], link['source_version_id'])).fetchone()
        _require(source is not None and source['kind'] == 'source'
                 and source['locale'] == metadata['source_locale']
                 and (source['sha256'], source['width'], source['height']) ==
                     (frame['png_sha256'], frame['width'], frame['height'])
                 and sha256(source['content']).hexdigest() == frame['png_sha256'],
                 'Native image differs from its retained database source evidence')
    return evidence


def _database_digest(conn, project_id, publication):
    """Pin only native source lineage; existing editor translations stay mutable."""
    proof = {'documents': [], 'images': []}
    for path, key in sorted(publication['documents'].items()):
        row = conn.execute('''SELECT d.id,b.source_hash,b.snapshot FROM documents d
            JOIN document_baselines b ON b.document_id=d.id
            WHERE d.project_id=? AND d.file_key=?''', (project_id, key)).fetchone()
        _require(row is not None and type(row['snapshot']) is str,
                 'Original parsed document evidence is missing')
        proof['documents'].append([path, key, row['id'], row['source_hash'],
                                   sha256(row['snapshot'].encode('utf-8')).hexdigest()])
    for path, link in sorted(publication['images'].items()):
        row = conn.execute('''SELECT v.project_id,v.graphic_id,v.blob_id,v.kind,v.locale,
            v.sha256,v.width,v.height,b.content FROM project_graphic_versions v
            JOIN project_graphics g ON g.project_id=v.project_id AND g.id=v.graphic_id
            JOIN project_graphic_blobs b ON b.project_id=v.project_id AND b.id=v.blob_id
            WHERE v.project_id=? AND v.graphic_id=? AND v.id=?
              AND typeof(b.content)='blob' AND length(b.content)<=33554432''',
            (project_id, link['graphic_id'], link['source_version_id'])).fetchone()
        _require(row is not None, 'Original native graphic evidence is missing')
        proof['images'].append([path, link, list(row)[:-1], sha256(row['content']).hexdigest()])
    return sha256(_encoded(proof)).hexdigest()


def _legacy(root, conn, project_id, registry, *, expected_import=None):
    row, metadata = _project(conn, project_id)
    identity = _id(metadata.get('_game_assets_import'))
    if expected_import is not None:
        _require(identity == expected_import, 'Project native binding changed', 'conflict')
    directory = within(root, 'game_assets', identity)
    _require(not within(directory, '.scriptneko-native-package-owner.json').exists(),
             'Portable 3 has no original upload intent; perform a new native import')
    job, _ = _read(within(directory, 'job.json'))
    manifest, _ = _read(within(directory, 'workspace', 'workspace.json'))
    publication, _ = _read(within(directory, 'publication.json'))
    _require(type(job) is dict and job.get('import_id') == identity and job.get('kind') == 'import'
             and job.get('state') == 'ready' and type(job.get('actor_id')) is int and job['actor_id'] > 0
             and type(job.get('inspection')) is dict,
             'Finish or reimport the original native operation before migration')
    intent = job.get('intent')
    context = _pair(intent)
    _require(_pair(metadata) == context, 'Project languages differ from the original upload intent', 'conflict')
    _require(type(job.get('project')) is dict and job['project'].get('id') == project_id
             and set(job['project']) <= _PROJECT_PUBLIC_FIELDS
             and job['project'].get('folder') == row['folder'] and intent.get('folder') == row['folder']
             and metadata.get('folder') == row['folder'],
             'Original native project ownership is invalid')
    if {'source_locale', 'target_locale'} & set(job['project']):
        _require(_pair(job['project']) == context, 'Original public project languages differ from its intent')
    expected_fields = {'api_version', 'workspace_id', 'profile', 'native_export_supported', 'sources', 'assets'}
    _require(type(manifest) is dict and set(manifest) == expected_fields
             and type(manifest['api_version']) is int and manifest['api_version'] == 1,
             'Only an explicit workspace 1 source is accepted; current workspaces need no adoption', 'version')
    # The historical shape is read only here. Runtime validation sees version 2.
    adopted = deepcopy(manifest) | {'api_version': 2, 'native_context': native_context_to_dict(context)}
    _, profile = validate_workspace_manifest(adopted)
    _require(job.get('profile') == manifest['profile']
             and intent.get('profile_id') == profile.profile_id and intent.get('profile_version') == profile.version
             and profile_to_dict(registry.get_profile(profile.profile_id, profile.version)) == manifest['profile'],
             'The original pinned game profile is unavailable or changed')
    sources = manifest['sources']
    selected = intent.get('sources')
    declared = intent.get('files')
    fingerprints = job.get('input_fingerprints')
    _require(type(selected) is list and all(type(name) is str for name in selected)
             and len(selected) == len(set(selected))
             and set(selected) == {s['name'] for s in sources}
             and type(declared) is list and declared == sorted(
                 [{'name': s['name'], 'size': s['size']} for s in sources], key=lambda s: s['name'])
             and fingerprints == {s['name']: {'sha256': s['sha256'], 'size': s['size']} for s in sources},
             'Original upload declarations and fingerprints are required; reimport instead of inferring them')
    evidence = _publication(root, conn, row, metadata, manifest, publication)
    for name in ('job.json', 'publication.json', 'workspace/workspace.json'):
        path = within(directory, name)
        evidence[path.relative_to(root).as_posix()] = _fingerprint(path)
    for source in sources:
        path = within(directory, 'workspace', source['original_path'])
        expected = {'size': source['size'], 'sha256': source['sha256']}
        _require(_matches(path, expected), 'Immutable native source differs from its original fingerprint')
        evidence[path.relative_to(root).as_posix()] = expected
    return row, metadata, job, manifest, publication, context, evidence, _database_digest(conn, project_id, publication)


def _metadata(raw, identity):
    values = _json(raw.encode('utf-8'))
    values['_game_assets_import'] = identity
    return _encoded(values).decode('utf-8')


def _checkpoint(callback, phase):
    if callback is not None:
        callback(phase)


def _journal(directory):
    value, _ = _read(within(directory, 'journal.json'))
    _require(type(value) is dict and set(value) == _JOURNAL_FIELDS
             and type(value['version']) is int and value['version'] == 1
             and type(value['state']) is str and value['state'] in {'preparing', 'prepared', 'published', 'complete'}
             and value['operation_id'] == directory.name and type(value['old_evidence']) is dict
             and type(value['new_tree']) is dict
             and type(value['created_at']) in (int, float) and 0 <= value['created_at'] <= 253402300799
             and math.isfinite(value['created_at'])
             and all(type(value[k]) is str and _HASH.fullmatch(value[k])
                     for k in ('old_metadata_sha256', 'new_metadata_sha256', 'old_database_sha256')),
             'Migration journal is invalid', 'conflict')
    for key in ('operation_id', 'project_id', 'old_import_id'):
        _id(value[key])
    _require(value['operation_id'] != value['old_import_id'], 'Migration must use a new operation ID', 'conflict')
    _pair(value['native_context'])
    for records in (value['old_evidence'], value['new_tree']):
        _require(len(records) <= MAX_TREE_FILES, 'Journal file inventory exceeds its budget', 'limit')
        for name, record in records.items():
            within(directory, name)
            _require(type(record) is dict and set(record) == {'size', 'sha256'}
                     and type(record['size']) is int and 0 <= record['size'] <= MAX_TREE_BYTES
                     and type(record['sha256']) is str and _HASH.fullmatch(record['sha256']),
                     'Migration file witness is invalid', 'conflict')
    return value


def _verify_evidence(root, journal):
    for relative, expected in journal['old_evidence'].items():
        _require(_matches(within(root, relative), expected),
                 'Retained original evidence changed; nothing was rebound', 'conflict')


def _verify_database(root, conn, journal):
    publication, _ = _read(within(root, 'game_assets', journal['old_import_id'], 'publication.json'))
    _require(_database_digest(conn, journal['project_id'], publication) == journal['old_database_sha256'],
             'Native database source lineage changed; nothing was rebound', 'conflict')


def _verify_units(conn, row, workspace, publication, formats):
    for asset in workspace.manifest['assets']:
        if asset['kind'] != 'dialogue':
            continue
        key = publication['documents'][asset['document_path']]
        baseline = conn.execute('''SELECT b.snapshot FROM document_baselines b JOIN documents d
            ON d.id=b.document_id WHERE d.project_id=? AND d.file_key=?''', (row['id'], key)).fetchone()
        _require(baseline is not None and type(baseline['snapshot']) is str,
                 'Original parsed document unit evidence is missing; reimport instead')
        snapshot = _json(baseline['snapshot'].encode('utf-8'))
        _require(type(snapshot) is dict and type(snapshot.get('units')) is list,
                 'Original parsed document unit evidence is invalid')
        codec = asset['codec']
        path = within(workspace.root, asset['document_path'])
        _require(path.stat().st_size == asset['native_size'] and asset['native_size'] <= MAX_METADATA,
                 'Parsed native document exceeds its original byte boundary')
        with path.open('rb') as stream:
            raw = stream.read(asset['native_size'] + 1)
        _require(len(raw) == asset['native_size'], 'Parsed native document changed during verification', 'conflict')
        document = formats.parse(codec['codec_id'], raw, codec['config'])
        _require([asdict(unit) for unit in document.units] == snapshot['units'],
                 'Reinspection changed parsed document identities or values; reimport instead')


def _new_job(job, journal):
    result = deepcopy(job)
    # Workspace-1 historical imports always admitted both editable kinds.
    result['intent']['import_kinds'] = list(ALL_IMPORT_KINDS)
    result.pop('upload', None)  # Part paths belong only to the retained old operation.
    inspection = deepcopy(job.get('inspection', {}))
    inspection['native_context'] = journal['native_context']
    inspection['import_kinds'] = list(ALL_IMPORT_KINDS)
    result.update(import_id=journal['operation_id'], revision=1, state='ready', error=None,
                  inspection=inspection, created_at=journal['created_at'])
    return result


def _verify_new(root, location, journal):
    """A journal hash never substitutes for native ownership and lineage checks."""
    original = within(root, 'game_assets', journal['old_import_id'])
    old, _ = _read(within(original, 'workspace/workspace.json'))
    old_job, _ = _read(within(original, 'job.json'))
    new_job, _ = _read(within(location, 'job.json'))
    owner, _ = _read(within(location, 'migration-owner.json'))
    _require(owner == {'operation_id': journal['operation_id'], 'project_id': journal['project_id'],
                       'old_import_id': journal['old_import_id']}, 'New baseline ownership changed', 'conflict')
    _require(type(old) is dict and set(old) == {'api_version', 'workspace_id', 'profile',
                                               'native_export_supported', 'sources', 'assets'}
             and type(old['api_version']) is int and old['api_version'] == 1,
             'Retained workspace is not the original version 1 baseline', 'conflict')
    validate_workspace_manifest(old | {'api_version': 2, 'native_context': journal['native_context']})
    _require(type(old_job) is dict and old_job.get('import_id') == journal['old_import_id']
             and old_job.get('kind') == 'import' and old_job.get('state') == 'ready'
             and type(old_job.get('inspection')) is dict and type(old_job.get('project')) is dict
             and set(old_job['project']) <= _PROJECT_PUBLIC_FIELDS
             and old_job['project'].get('id') == journal['project_id']
             and _pair(old_job.get('intent')) == _pair(journal['native_context'])
             and new_job == _new_job(old_job, journal), 'New native operation differs from its original intent', 'conflict')
    workspace = load_workspace(within(location, 'workspace'))
    current = workspace.manifest
    _require(current['workspace_id'] != old['workspace_id']
             and current['native_context'] == journal['native_context']
             and {k: v for k, v in current.items() if k not in {'workspace_id', 'api_version', 'native_context'}}
                 == {k: v for k, v in old.items() if k not in {'workspace_id', 'api_version'}},
             'New workspace differs from its retained native evidence', 'conflict')
    paths = {'job.json', 'publication.json', 'migration-owner.json', 'workspace/workspace.json'}
    for source in current['sources']:
        name = 'workspace/' + source['original_path']
        _require(journal['new_tree'].get(name) == {'size': source['size'], 'sha256': source['sha256']},
                 'New immutable source differs from its original evidence', 'conflict')
        paths.add(name)
    for asset in current['assets']:
        records = ([{'path': asset['document_path'], 'sha256': asset['native_sha256'], 'size': asset['native_size']}]
                   if asset['kind'] == 'dialogue' else
                   [{'path': f['image_path'], 'sha256': f['png_sha256']} for f in asset['frames']])
        for record in records:
            name = 'workspace/' + record['path']
            expected = journal['new_tree'].get(name)
            _require(expected is not None and expected['sha256'] == record['sha256']
                     and ('size' not in record or expected['size'] == record['size']),
                     'New asset differs from its native document/frame evidence', 'conflict')
            paths.add(name)
    _require(set(journal['new_tree']) == paths, 'New baseline contains an unexpected file inventory', 'conflict')
    old_publication = _fingerprint(within(original, 'publication.json'))
    _require(_matches(within(location, 'publication.json'), old_publication),
             'New native publication differs from the retained graph', 'conflict')


def _prepare(root, conn, directory, journal, registry, formats, reserve_bytes, failpoint):
    row, metadata, job, old, publication, context, evidence, database_digest = _legacy(
        root, conn, journal['project_id'], registry, expected_import=journal['old_import_id'])
    _require(evidence == journal['old_evidence']
             and database_digest == journal['old_database_sha256']
             and sha256(row['metadata'].encode('utf-8')).hexdigest() == journal['old_metadata_sha256']
             and native_context_to_dict(context) == journal['native_context'],
             'Original migration intent changed', 'conflict')
    prepared = within(directory, 'prepared')
    owner = {'operation_id': journal['operation_id'], 'project_id': journal['project_id'],
             'old_import_id': journal['old_import_id']}
    if not prepared.exists():
        prepared.mkdir()
        _atomic(within(prepared, 'migration-owner.json'), owner)
    else:
        _require(_read(within(prepared, 'migration-owner.json'))[0] == owner,
                 'Prepared baseline has a different owner', 'conflict')
    destination = within(prepared, 'workspace')
    if destination.exists():
        created = load_workspace(destination)
    else:
        original_root = within(root, 'game_assets', journal['old_import_id'], 'workspace')
        with ExitStack() as stack:
            streams = {s['name']: stack.enter_context(within(original_root, s['original_path']).open('rb'))
                       for s in old['sources']}
            created = create_workspace(streams, profile_from_dict(old['profile']), destination,
                                       registry, formats, context=context,
                                       selected_sources=job['intent']['sources'], reserve_bytes=reserve_bytes)
    normalized = {k: v for k, v in created.manifest.items()
                  if k not in {'workspace_id', 'api_version', 'native_context'}}
    expected = {k: v for k, v in old.items() if k not in {'workspace_id', 'api_version'}}
    _require(normalized == expected and created.native_context == context,
             'Reinspection changed native member/document/frame evidence; reimport instead')
    _verify_units(conn, row, created, publication, formats)
    _atomic(within(prepared, 'job.json'), _new_job(job, journal))
    # The native publication graph is unchanged, including existing graphic IDs.
    _, old_publication = _read(within(root, 'game_assets', journal['old_import_id'], 'publication.json'))
    target = within(prepared, 'publication.json')
    with target.open('wb') as stream:
        stream.write(old_publication)
        stream.flush()
        os.fsync(stream.fileno())
    _require(_read(target)[0] == publication, 'Publication changed during migration', 'conflict')
    _verify_evidence(root, journal)
    _verify_database(root, conn, journal)
    journal.update(state='prepared', new_tree=_tree(prepared))
    _atomic(within(directory, 'journal.json'), journal)
    _checkpoint(failpoint, 'prepared')


def _finish(root, conn, directory, journal, failpoint):
    _verify_evidence(root, journal)
    prepared = within(directory, 'prepared')
    target = within(root, 'game_assets', journal['operation_id'])
    location = target if target.exists() else prepared
    _require(location.is_dir() and _tree(location, journal['new_tree']) == journal['new_tree'],
             'Prepared or published baseline changed', 'conflict')
    _verify_new(root, location, journal)
    _require(not (target.exists() and prepared.exists()), 'Migration has conflicting baseline publications', 'conflict')
    conn.execute('BEGIN IMMEDIATE')
    try:
        _verify_database(root, conn, journal)
        row, _ = _project(conn, journal['project_id'])
        current_hash = sha256(row['metadata'].encode('utf-8')).hexdigest()
        _require(current_hash in {journal['old_metadata_sha256'], journal['new_metadata_sha256']},
                 'Project metadata changed; the old baseline was retained', 'conflict')
        if current_hash == journal['new_metadata_sha256']:
            _require(target.exists(), 'Committed binding has no published baseline', 'conflict')
            conn.rollback()
        else:
            if not target.exists():
                rename_new_directory(prepared, target)
            journal['state'] = 'published'
            _atomic(within(directory, 'journal.json'), journal)
            _checkpoint(failpoint, 'published')
            replacement = _metadata(row['metadata'], journal['operation_id'])
            _require(sha256(replacement.encode('utf-8')).hexdigest() == journal['new_metadata_sha256'],
                     'Prepared project binding changed', 'conflict')
            _verify_evidence(root, journal)
            changed = conn.execute('UPDATE projects SET metadata=? WHERE id=? AND metadata=?',
                                   (replacement, row['id'], row['metadata']))
            _require(changed.rowcount == 1, 'Project binding changed concurrently', 'conflict')
            _checkpoint(failpoint, 'metadata_written')
            conn.commit()
            _checkpoint(failpoint, 'committed')
    except BaseException:
        conn.rollback()
        raise
    journal['state'] = 'complete'
    _atomic(within(directory, 'journal.json'), journal)
    return {'state': 'complete', 'operation_id': journal['operation_id'], 'project_id': journal['project_id'],
            'old_import_id': journal['old_import_id'], 'new_import_id': journal['operation_id'],
            'native_context': journal['native_context'], 'retained_original': True}


class OfflineNativeContextMigration:
    """One lease around codec lifecycle, inspection, publication and cleanup."""
    def __init__(self, data_directory):
        self.root = _root(data_directory)
        self.connection = None
        self.lease = None

    def __enter__(self):
        _require(self.lease is None, 'Migration session is already open', 'invalid')
        self.lease = DataDirectoryLock(self.root).acquire()
        try:
            self.connection = _connection(self.root)
        except BaseException:
            self.lease.close()
            self.lease = None
            raise
        return self

    def __exit__(self, *_):
        try:
            if self.connection is not None:
                self.connection.close()
        finally:
            if self.lease is not None:
                self.lease.close()
            self.connection = self.lease = None

    def _ready(self):
        _require(self.connection is not None and self.lease is not None,
                 'Use an open offline migration session', 'invalid')
        return self.root, self.connection

    def plan(self, project_id, *, registry):
        root, conn = self._ready()
        project_id = _id(project_id)
        _, _, job, manifest, _, context, _, _ = _legacy(root, conn, project_id, registry)
        return {'project_id': project_id, 'old_import_id': job['import_id'],
                'native_context': native_context_to_dict(context), 'workspace_version': 1,
                'sources': len(manifest['sources']), 'assets': len(manifest['assets']),
                'requires_reinspection': True, 'portable3_conversion_supported': False}

    def migrate(self, project_id, operation_id, *, registry, formats,
                reserve_bytes=128 * 1024**2, failpoint=None):
        """Explicit create-only migration or exact replay of its durable journal."""
        root, conn = self._ready()
        project_id, operation_id = _id(project_id), _id(operation_id)
        directory = within(root, 'native-context-migrations', operation_id)
        if directory.exists():
            journal = _journal(directory)
            _require(journal['project_id'] == project_id, 'Operation belongs to a different project', 'conflict')
        else:
            row, _, job, _, _, context, evidence, database_digest = _legacy(root, conn, project_id, registry)
            _require(operation_id != job['import_id'] and not within(root, 'game_assets', operation_id).exists(),
                     'Migration requires a new unused operation ID', 'conflict')
            journal = {'version': 1, 'operation_id': operation_id, 'project_id': project_id,
                       'old_import_id': job['import_id'], 'state': 'preparing', 'created_at': time(),
                       'old_metadata_sha256': sha256(row['metadata'].encode('utf-8')).hexdigest(),
                       'new_metadata_sha256': sha256(_metadata(row['metadata'], operation_id).encode('utf-8')).hexdigest(),
                       'native_context': native_context_to_dict(context), 'old_evidence': evidence,
                       'old_database_sha256': database_digest, 'new_tree': {}}
            directory.mkdir(parents=True, exist_ok=False)
            _atomic(within(directory, 'journal.json'), journal)
        if journal['state'] == 'preparing':
            _prepare(root, conn, directory, journal, registry, formats, reserve_bytes, failpoint)
        return _finish(root, conn, directory, journal, failpoint)

    def recover(self, operation_id, *, registry, formats, reserve_bytes=128 * 1024**2, failpoint=None):
        root, _ = self._ready()
        operation_id = _id(operation_id)
        journal = _journal(within(root, 'native-context-migrations', operation_id))
        return self.migrate(journal['project_id'], operation_id, registry=registry, formats=formats,
                            reserve_bytes=reserve_bytes, failpoint=failpoint)


def plan_native_context(data_directory, project_id, *, registry):
    """Validate original intent and retained evidence; never create a new baseline."""
    with OfflineNativeContextMigration(data_directory) as migration:
        return migration.plan(project_id, registry=registry)


def migrate_native_context(data_directory, project_id, operation_id, *, registry, formats,
                           reserve_bytes=128 * 1024**2, failpoint=None):
    with OfflineNativeContextMigration(data_directory) as migration:
        return migration.migrate(project_id, operation_id, registry=registry, formats=formats,
                                 reserve_bytes=reserve_bytes, failpoint=failpoint)


def recover_native_context(data_directory, operation_id, *, registry, formats,
                           reserve_bytes=128 * 1024**2, failpoint=None):
    """Resume only a named journal; no startup discovery or automatic adoption."""
    with OfflineNativeContextMigration(data_directory) as migration:
        return migration.recover(operation_id, registry=registry, formats=formats,
                                 reserve_bytes=reserve_bytes, failpoint=failpoint)
