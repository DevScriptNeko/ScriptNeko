"""Host-owned portable native baselines; codecs never run during ZIP restore.

Local operation IDs and job receipts are deliberately not portable. Original
archive bytes, canonical profiles and source/frame lineage are portable data.
"""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import re
from uuid import uuid4

from scriptneko.game_assets.contracts import GameAssetError, profile_from_dict
from scriptneko.game_assets.context import NativePackageContext, native_context_from_dict
from scriptneko.game_assets.locale_admission import validate_source_locale
from scriptneko.game_assets.workspace import load_workspace, validate_workspace_manifest
from scriptneko.game_assets.import_scope import ALL_IMPORT_KINDS, validate_import_kinds
from scriptneko.paths import within

from .archive import (PackageError, json_bytes, write_member, write_stream_member,
                      extract_stream_member, safe_path)

DATA_PATH = 'data/native-game-assets.json'
_ID = re.compile(r'[a-f0-9]{32}\Z')


def validate_context(value, metadata):
    """Bind portable lineage to project languages without resolving a codec."""
    if value is None:
        return
    try:
        context = native_context_from_dict(value['workspace']['native_context'])
        project_context = NativePackageContext(metadata['source_locale'], metadata['target_locale'])
    except (KeyError, TypeError, ValueError) as error:
        raise PackageError('invalid', 'Portable native language binding is missing or invalid') from error
    if context != project_context:
        raise PackageError('invalid', 'Portable native language binding differs from project languages')
    try:
        kinds = validate_import_kinds(value.get('import_kinds', list(ALL_IMPORT_KINDS)))
        profile = profile_from_dict(value['workspace']['profile'])
        validate_source_locale(profile, context,
            selected_sources=[source['name'] for source in value['workspace']['sources']],
            import_kinds=list(kinds))
    except (GameAssetError, KeyError, TypeError) as error:
        raise PackageError('invalid', 'Portable native import scope is invalid') from error
    if any(asset['kind'] not in kinds for asset in value['workspace']['assets']):
        raise PackageError('invalid', 'Portable native assets conflict with their frozen import scope')


def capture(source, directory, files, sections, limits, *, metadata):
    if source is None:
        write_member(directory, DATA_PATH, json_bytes(None), files)
        return None
    if type(source) is not dict or set(source) - {'import_kinds'} != {'workspace', 'publication', 'manifest_sha256'}:
        raise PackageError('invalid', 'Native package source requires a workspace and publication')
    try:
        workspace = load_workspace(source['workspace'])
    except (ValueError, OSError) as error:
        raise PackageError('invalid', 'Native workspace lineage is unavailable') from error
    if sha256(json_bytes(workspace.manifest)).hexdigest() != source['manifest_sha256']:
        raise PackageError('invalid', 'Native workspace changed after its import binding was verified')
    try:
        kinds = validate_import_kinds(source.get('import_kinds', list(ALL_IMPORT_KINDS)))
    except GameAssetError as error:
        raise PackageError('invalid', 'Native package source has an invalid import scope') from error
    envelope = {'api_version': 1, 'workspace': deepcopy(workspace.manifest),
                'import_kinds': list(kinds),
                'publication': deepcopy(source['publication']), 'originals': {}, 'documents': {}}
    validate_context(envelope, metadata)
    for original in workspace.manifest['sources']:
        name = 'native/' + original['sha256'] + '.bin'
        if name not in files:
            with within(workspace.root, original['original_path']).open('rb') as stream:
                write_stream_member(directory, name, stream, files, size=original['size'], digest=original['sha256'],
                                    limits=limits, kind='native')
        envelope['originals'][original['original_path']] = name
    for asset in workspace.manifest['assets']:
        if asset['kind'] != 'dialogue':
            continue
        path = asset['document_path']
        try:
            file_key = envelope['publication']['documents'][path]
        except (KeyError, TypeError) as error:
            raise PackageError('invalid', 'Native scenario publication is missing') from error
        envelope['documents'][path] = 'project/' + file_key
    validate(envelope, files, sections, metadata=metadata, max_bytes=limits.max_bytes)
    if load_workspace(source['workspace']).manifest != workspace.manifest:
        raise PackageError('conflict', 'Native workspace changed during portable capture')
    raw = json_bytes(envelope)
    if len(raw) > 64 * 1024**2:
        raise PackageError('too_large', 'Native lineage exceeds 64 MiB')
    write_member(directory, DATA_PATH, raw, files)
    return envelope


def validate(value, files, sections, *, metadata, max_bytes=16 * 1024**3):
    """Validate data/asset/graph relationships, without opening an engine codec."""
    native_files = {name for name, descriptor in files.items() if descriptor['kind'] == 'native'}
    if value is None:
        if native_files:
            raise PackageError('invalid', 'Native archive bytes have no native lineage')
        return
    if (type(value) is not dict or set(value) - {'import_kinds'} != {'api_version', 'workspace', 'publication', 'originals', 'documents'}
            or type(value['api_version']) is not int or value['api_version'] != 1):
        raise PackageError('invalid', 'Unsupported native package envelope')
    try:
        manifest, _ = validate_workspace_manifest(value['workspace'])
    except (GameAssetError, TypeError, KeyError) as error:
        raise PackageError('invalid', 'Native workspace manifest is invalid') from error
    validate_context(value, metadata)
    originals = value['originals']
    documents = value['documents']
    publication = value['publication']
    if (type(originals) is not dict or type(documents) is not dict or type(publication) is not dict
            or set(publication) != {'documents', 'images'}
            or type(publication['documents']) is not dict or type(publication['images']) is not dict):
        raise PackageError('invalid', 'Native publication mappings are invalid')
    if any(type(key) is not str or type(reference) is not str
           for mapping in (originals, documents, publication['documents']) for key, reference in mapping.items()):
        raise PackageError('invalid', 'Native source references must be paths')
    sources = {source['original_path']: source for source in manifest['sources']}
    logical_bytes = sum(source['size'] for source in sources.values())
    logical_bytes += sum(asset['native_size'] for asset in manifest['assets'] if asset['kind'] == 'dialogue')
    if logical_bytes > max_bytes:
        raise PackageError('too_large', 'Expanded native workspace exceeds package staging limits')
    if set(originals) != set(sources) or set(originals.values()) != native_files:
        raise PackageError('invalid', 'Native original archive inventory differs from its lineage')
    for path, source in sources.items():
        name = originals[path]
        expected_name = 'native/' + source['sha256'] + '.bin'
        descriptor = files.get(name)
        if (name != expected_name or not descriptor or descriptor['kind'] != 'native'
                or (descriptor['size'], descriptor['sha256']) != (source['size'], source['sha256'])):
            raise PackageError('invalid', 'Native original bytes differ from their archive evidence')
    dialogue_assets = {asset['document_path']: asset for asset in manifest['assets'] if asset['kind'] == 'dialogue'}
    frames = {frame['image_path']: frame for asset in manifest['assets'] if asset['kind'] == 'image' for frame in asset['frames']}
    if (set(documents) != set(dialogue_assets) or set(publication['documents']) != set(dialogue_assets)
            or set(publication['images']) != set(frames)
            or len(set(publication['documents'].values())) != len(dialogue_assets)):
        raise PackageError('invalid', 'Native published assets differ from the workspace')
    for path, asset in dialogue_assets.items():
        key = publication['documents'][path]
        safe_path(key)
        reference = documents[path]
        descriptor = files.get(reference)
        if (reference != 'project/' + key or not descriptor or descriptor['kind'] != 'project'
                or descriptor['size'] != asset['native_size'] or descriptor['sha256'] != asset['native_sha256']):
            raise PackageError('invalid', 'Native scenario bytes differ from their immutable baseline')
    graphics = {row['id']: row for row in sections.get('project_graphics', [])}
    versions = {row['id']: row for row in sections.get('project_graphic_versions', [])}
    used = set()
    for path, frame in frames.items():
        link = publication['images'][path]
        if (type(link) is not dict or set(link) != {'graphic_id', 'source_version_id'}
                or any(type(identity) is not str or not _ID.fullmatch(identity) for identity in link.values())
                or link['graphic_id'] in used):
            raise PackageError('invalid', 'Native frame identities are invalid or duplicated')
        used.add(link['graphic_id'])
        graphic = graphics.get(link['graphic_id'])
        version = versions.get(link['source_version_id'])
        if (not graphic or not version or version['graphic_id'] != graphic['id'] or version['kind'] != 'source'
                or (version['sha256'], version['width'], version['height']) !=
                   (frame['png_sha256'], frame['width'], frame['height'])):
            raise PackageError('invalid', 'Native frame conflicts with portable graphics source evidence')


def remap(value, maps):
    if value is None:
        return None
    publication = deepcopy(value['publication'])
    try:
        for link in publication['images'].values():
            link['graphic_id'] = maps['project_graphics'][link['graphic_id']]
            link['source_version_id'] = maps['project_graphic_versions'][link['source_version_id']]
    except KeyError as error:
        raise PackageError('invalid', 'Native frame cannot be rebound to its imported graphics') from error
    return {'import_id': uuid4().hex, 'publication': publication,
            'import_kinds': list(validate_import_kinds(value.get('import_kinds', list(ALL_IMPORT_KINDS))))}


def stage(package, archive, directory, native, limits):
    """Stage original archives/scenarios and remapped publication, not old jobs.

    PNG sources already travel in the normal graphics graph. Native export reads
    original archive members; it needs no duplicate workspace PNG cache.
    """
    value = package.native_game_assets
    validate_context(value, package.metadata)
    if value is None:
        if native is not None:
            raise PackageError('invalid', 'Native import mapping has no native payload')
        return None
    if (type(native) is not dict or set(native) != {'import_id', 'publication', 'import_kinds'}
            or type(native['import_id']) is not str or not _ID.fullmatch(native['import_id'])):
        raise PackageError('invalid', 'Native staging requires a new remapped import identity')
    if native['import_kinds'] != value.get('import_kinds', list(ALL_IMPORT_KINDS)):
        raise PackageError('invalid', 'Native staging scope differs from its portable source')
    root = Path(directory) / 'native-game-assets'
    root.mkdir(exist_ok=False)
    workspace = root / 'workspace'
    workspace.mkdir()
    for field in ('originals', 'documents'):
        for relative, reference in value[field].items():
            target = within(workspace, relative)
            descriptor = package.files[reference]
            extract_stream_member(archive, archive.getinfo(reference), descriptor, target,
                                  maximum=limits.max_bytes, reserve_bytes=limits.min_free_bytes)
    write_member(workspace, 'workspace.json', json_bytes(value['workspace']), {})
    write_member(root, 'publication.json', json_bytes(native['publication']), {})
    return root
