"""One native language binding across import intent, workspace and project.

No language defaults belong here: a missing original intent is a migration
error, rather than permission to infer history from mutable project settings.
"""
from collections.abc import Mapping

from scriptneko.game_assets.context import NativePackageContext
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.import_scope import ALL_IMPORT_KINDS, native_import_kinds


def native_context(values):
    if not isinstance(values, Mapping):
        raise GameAssetError('lineage', 'Native language binding is missing')
    try:
        return NativePackageContext(values['source_locale'], values['target_locale'])
    except (KeyError, TypeError, ValueError) as error:
        raise GameAssetError('lineage', 'Native language binding is missing or invalid; migrate or reimport') from error


def validate_project_context(job, project):
    context = native_context(job.get('intent'))
    if (project is None or job.get('kind') != 'import' or not isinstance(job.get('project'), dict)
            or job['project'].get('id') != project.id
            or job['project'].get('folder') != project.folder
            or job['intent'].get('folder') != project.folder
            or project.metadata.get('_game_assets_import') != job.get('import_id')
            or native_context(project.metadata) != context):
        raise GameAssetError('lineage', 'Native import and project language binding differ')
    return context


def _received_sources(job, sources):
    files = job['intent'].get('files')
    fingerprints = job.get('input_fingerprints')
    if (type(files) is not list or type(fingerprints) is not dict
            or any(type(item) is not dict or set(item) != {'name', 'size'}
                   or type(item['name']) is not str or type(item['size']) is not int for item in files)
            or any(type(item) is not dict or set(item) != {'sha256', 'size'}
                   or type(item['sha256']) is not str or type(item['size']) is not int
                   for item in fingerprints.values())):
        return False
    return (files == sorted([{'name': source['name'], 'size': source['size']} for source in sources],
                            key=lambda source: source['name'])
            and fingerprints == {source['name']: {'sha256': source['sha256'], 'size': source['size']}
                                 for source in sources})


def validate_import_binding(job, workspace, project):
    context = validate_project_context(job, project)
    manifest = workspace.manifest
    intent = job['intent']
    kinds = native_import_kinds(intent)
    if (workspace.native_context != context or manifest['profile'] != job.get('profile')
            or manifest.get('import_kinds', list(ALL_IMPORT_KINDS)) != list(kinds)
            or any(asset['kind'] not in kinds for asset in manifest['assets'])
            or type(job.get('inspection')) is not dict
            or job['inspection'].get('import_kinds') != list(kinds)
            or any(job['inspection'].get(kind) != sum(asset['kind'] == kind for asset in manifest['assets'])
                   for kind in ('dialogue', 'image'))
            or intent.get('profile_id') != manifest['profile']['profile_id']
            or intent.get('profile_version') != manifest['profile']['version']
            or type(intent.get('sources')) is not list
            or any(type(name) is not str for name in intent['sources'])
            or len(intent['sources']) != len(set(intent['sources']))
            or set(intent['sources']) != {source['name'] for source in manifest['sources']}
            or not _received_sources(job, manifest['sources'])):
        raise GameAssetError('lineage', 'Native workspace differs from its frozen import intent')
    return context
