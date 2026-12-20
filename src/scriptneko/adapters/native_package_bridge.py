"""Host publication of portable native baselines alongside project ZIP imports."""
from hashlib import sha256
from pathlib import Path
from time import time

from scriptneko.game_assets.workspace import load_workspace
from scriptneko.game_assets.context import native_context_to_dict
from scriptneko.game_assets.import_scope import native_import_kinds, validate_import_kinds
from scriptneko.paths import within
from scriptneko.project_packages import PackageError
from scriptneko.project_packages.archive import json_bytes, strict_json, tree_snapshot
from scriptneko.adapters.recipe_storage import atomic_write
from .persistence.projects import ProjectsRepository
from .native_game_binding import native_context, validate_import_binding

OWNER_FILE = '.scriptneko-native-package-owner.json'


def capture_source(runtime, conn, project_id):
    project = ProjectsRepository(conn).get(project_id)
    identity = project.metadata.get('_game_assets_import')
    if not identity:
        return None
    imports = runtime.game_asset_projects
    job = imports._load(identity)
    if job['state'] != 'ready' or job.get('kind') != 'import' or job['project']['id'] != project_id:
        raise PackageError('state', 'Finish the native game import before exporting this project')
    directory = imports._directory(identity)
    workspace = load_workspace(within(directory, 'workspace'))
    try:
        validate_import_binding(job, workspace, project)
    except ValueError as error:
        raise PackageError('invalid', 'Native import and portable project language binding differ') from error
    publication = within(directory, 'publication.json')
    if not publication.is_file() or publication.stat().st_size > 64 * 1024**2:
        raise PackageError('invalid', 'Native project lineage is unavailable')
    return {'workspace': within(directory, 'workspace'),
            'import_kinds': list(native_import_kinds(job['intent'])),
            'manifest_sha256': sha256(json_bytes(workspace.manifest)).hexdigest(),
            'publication': strict_json(publication.read_bytes(), maximum=64 * 1024**2)}


def prepare(runtime, conn, imported, native_path, actor_id, owner):
    if imported.native is None:
        if native_path is not None:
            raise PackageError('invalid', 'Unexpected native staging directory')
        return None
    if native_path is None:
        raise PackageError('invalid', 'Native project staging is missing')
    source = load_workspace(within(native_path, 'workspace'))
    manifest = source.manifest
    identity = imported.native['import_id']
    project = ProjectsRepository(conn).get(owner['project_id'])
    if not project or project.metadata.get('_game_assets_import') != identity:
        raise PackageError('invalid', 'Native staging does not match the new project')
    context = source.native_context
    kinds = validate_import_kinds(imported.native['import_kinds'])
    if native_context(project.metadata) != context:
        raise PackageError('invalid', 'Native staging languages differ from the imported project')
    profile = manifest['profile']
    counts = {kind: sum(1 for item in manifest['assets'] if item['kind'] == kind) for kind in ('dialogue', 'image')}
    inspection = {'profile_id': profile['profile_id'], 'profile_version': profile['version'],
                  'native_context': native_context_to_dict(context),
                  'import_kinds': list(kinds),
                  'native_export_supported': manifest['native_export_supported'], **counts,
                  'archive_bytes': sum(item['size'] for item in manifest['sources']),
                  'sources': [{'name': item['name'], 'size': item['size']} for item in manifest['sources']]}
    job = {'import_id': identity, 'actor_id': actor_id, 'kind': 'import', 'state': 'ready', 'revision': 1,
           'intent': {'name': project.metadata['name'], 'folder': project.folder,
                      'profile_id': profile['profile_id'], 'profile_version': profile['version'],
                      'source_locale': context.source_locale,
                      'target_locale': context.target_locale,
                      'import_kinds': list(kinds),
                      'files': sorted([{'name': item['name'], 'size': item['size']} for item in manifest['sources']],
                                      key=lambda item: item['name']),
                      'sources': [item['name'] for item in manifest['sources']]},
           'profile': profile, 'project': project.public(), 'inspection': inspection,
           'input_fingerprints': {item['name']: {'sha256': item['sha256'], 'size': item['size']} for item in manifest['sources']},
           'progress': {'phase': 'complete', 'done': len(manifest['assets']), 'total': len(manifest['assets'])},
           'files': sorted(item['document_path'] for item in manifest['assets']
                           if item['kind'] == 'dialogue' and item['units'] > 0), 'templates': project.public()['templates'],
           'error': None, 'created_at': time()}
    atomic_write(within(native_path, 'job.json'), json_bytes(job))
    atomic_write(within(native_path, OWNER_FILE), json_bytes(owner))
    return {'import_id': identity, 'owner': owner, 'snapshot': tree_snapshot(native_path)}


def publish(runtime, native_path, evidence):
    if evidence is None:
        return
    target = runtime.game_asset_projects._directory(evidence['import_id'])
    if target.exists() or target.is_symlink() or target.is_junction():
        raise PackageError('conflict', 'New native baseline directory already exists')
    native_path.rename(target)


def recover(runtime, evidence, operation_directory, *, committed):
    if evidence is None:
        return
    if (type(evidence) is not dict or set(evidence) != {'import_id', 'owner', 'snapshot'}
            or type(evidence['snapshot']) is not dict):
        raise PackageError('conflict', 'Invalid native publication evidence')
    target = runtime.game_asset_projects._directory(evidence['import_id'])
    if target.exists():
        marker = within(target, OWNER_FILE)
        if (not marker.is_file() or strict_json(marker.read_bytes()) != evidence['owner']
                or tree_snapshot(target) != evidence['snapshot']):
            raise PackageError('conflict', 'Native publication changed; retained for inspection')
        if not committed:
            destination = within(operation_directory, 'recovered-native-' + evidence['import_id'])
            if destination.exists():
                raise PackageError('conflict', 'Native recovery destination already exists')
            target.rename(destination)
    elif committed:
        raise PackageError('conflict', 'Committed project is missing its native baseline publication')
