# SPDX-License-Identifier: GPL-3.0-only
"""Native exports from frozen project revisions and approved image versions.

The game-specific work belongs to codecs. This bridge owns project authority,
database witnesses, bounded replacement spooling and durable export receipts.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
from tempfile import SpooledTemporaryFile
from time import time
import re
import unicodedata
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from scriptneko.game_assets.contracts import CodecRef, GameAssetError, MAX_ARCHIVE_BYTES, MAX_GAME_SOURCES, configuration, member_name
from scriptneko.game_assets.workspace import export_workspace, load_workspace, _format_pin, _parse_document, _render_document, _RESERVE
from .native_game_binding import native_context, validate_import_binding
from scriptneko.game_assets.import_scope import native_import_kinds
from scriptneko.paths import within
from scriptneko.services.projects import ProjectsService
from scriptneko.sdk import Cancellation, Invocation
from scriptneko.sdk._scope import invocation_scope

from .game_asset_projects import _atomic, _hash

_JSON_LIMIT = 64 * 1024**2
_TEXT_LIMIT = 256 * 1024**2
_BUNDLE_MEMORY = 8 * 1024**2
_BUNDLE_CHUNK = 1024 * 1024


class _BundleFile(SpooledTemporaryFile):
    """Caller-owned, bounded spool that releases admission even on failure."""
    def __init__(self, directory, maximum, release):
        self._release = release
        self._maximum = maximum
        self._directory = directory
        super().__init__(max_size=_BUNDLE_MEMORY, mode='w+b', dir=directory)

    def write(self, value):
        if self.tell() + len(value) > self._maximum:
            raise GameAssetError('limit', 'Native ZIP exceeds its admitted output byte budget')
        allocation = (len(value) if self._rolled else
                      self.tell() + len(value) if self.tell() + len(value) > _BUNDLE_MEMORY else 0)
        if allocation and shutil.disk_usage(self._directory).free < _RESERVE + allocation:
            raise GameAssetError('disk_space', 'Native ZIP preparation would consume the disk reserve')
        return super().write(value)

    def rollover(self):
        if not self._rolled:
            position = self.tell()
            self.seek(0, 2)
            size = self.tell()
            self.seek(position)
            if shutil.disk_usage(self._directory).free < _RESERVE + size:
                raise GameAssetError('disk_space', 'Native ZIP rollover would consume the disk reserve')
        return super().rollover()

    def close(self):
        try:
            super().close()
        finally:
            release = getattr(self, '_release', None)
            self._release = None
            if release is not None:
                release()


def _json(path):
    if not path.is_file() or path.stat().st_size > _JSON_LIMIT:
        raise GameAssetError('lineage', 'Native publication or snapshot is unavailable')
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (ValueError, UnicodeError) as error:
        raise GameAssetError('lineage', 'Native publication or snapshot is invalid') from error


def _digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, allow_nan=False,
                            sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()


def _include_images(value, *, code='invalid'):
    if type(value) is not bool:
        raise GameAssetError(code, 'Explicit boolean include_images choice required')
    return value


def _image_choice(job):
    # Historical durable exports always included approved localizations. This
    # interpretation does not rewrite their sealed snapshot/commit evidence.
    return _include_images(job.get('include_images', True), code='lineage')


def _snapshot_choice(snapshot, job):
    choice = _image_choice(job)
    if (type(snapshot) is not dict
            or _include_images(snapshot.get('include_images', True), code='snapshot_changed') != choice
            or type(snapshot.get('selection')) is not dict
            or _include_images(snapshot['selection'].get('include_images', True), code='snapshot_changed') != choice
            or type(snapshot.get('replacements')) is not dict
            or type(snapshot['replacements'].get('images')) is not dict
            or not choice and snapshot['replacements']['images']):
        raise GameAssetError('snapshot_changed', 'Native image selection differs from its frozen export intent')
    return choice


def _empty_keys(state, document_paths):
    """Explicit empty targets in the same attested editor revision snapshot."""
    result = {}
    for document in state['documents']:
        if document['path'] in document_paths:
            keys = sorted(row['unit_id'] for row in document['entries'] if row['target_text'] == '')
            if keys:
                result[document['path']] = keys
    return result


def _application_files(sources, paths):
    """A complete portable destination map, never a filesystem capability."""
    if (type(sources) is not list or not 1 <= len(sources) <= MAX_GAME_SOURCES
            or type(paths) is not dict):
        raise GameAssetError('lineage', 'Native application sources are invalid')
    names, destinations, result, total = set(), set(), [], 0
    for source in sources:
        if (type(source) is not dict or type(source.get('name')) is not str
                or type(source.get('size')) is not int or not 0 < source['size'] <= MAX_ARCHIVE_BYTES
                or type(source.get('sha256')) is not str
                or re.fullmatch(r'[a-f0-9]{64}', source['sha256']) is None):
            raise GameAssetError('lineage', 'Native application source evidence is invalid')
        name, path = source['name'], paths.get(source['name'])
        try:
            member_name(name)
            member_name(path)
            normalized_name = unicodedata.normalize('NFC', name).casefold()
            normalized_path = unicodedata.normalize('NFC', path).casefold()
        except (GameAssetError, UnicodeError) as error:
            raise GameAssetError('lineage', 'Native application requires portable relative paths') from error
        if unicodedata.normalize('NFC', name) != name or unicodedata.normalize('NFC', path) != path:
            raise GameAssetError('lineage', 'Native application paths must already use Unicode NFC')
        if (normalized_name in names or normalized_path in destinations
                or any(part.startswith('.scriptneko') for part in normalized_path.split('/'))
                or any(part.startswith('.scriptneko') for part in normalized_name.split('/'))):
            raise GameAssetError('lineage', 'Native application paths are ambiguous or reserved')
        names.add(normalized_name)
        destinations.add(normalized_path)
        result.append({'name': name, 'path': path, 'size': source['size'], 'sha256': source['sha256']})
        total += source['size']
    if set(paths) != {item['name'] for item in result} or total > MAX_ARCHIVE_BYTES:
        raise GameAssetError('lineage', 'Native application mapping differs from its source set')
    for inventory in (names, destinations):
        for name in inventory:
            parts = name.split('/')
            if any('/'.join(parts[:index]) in inventory for index in range(1, len(parts))):
                raise GameAssetError('lineage', 'Native application files collide with parent directories')
    for field in ('name', 'path'):
        directories = {}
        for item in result:
            parts = item[field].split('/')
            for index in range(1, len(parts)):
                prefix = '/'.join(parts[:index])
                canonical = prefix.casefold()
                if canonical in directories and directories[canonical] != prefix:
                    raise GameAssetError('lineage', 'Native application parent directory casing is inconsistent')
                directories[canonical] = prefix
    return sorted(result, key=lambda item: item['name'])


class GameAssetExports:
    def __init__(self, imports):
        self.imports = imports
        self.runtime = imports.runtime
        self._bundles = {}

    def _public(self, job):
        return self.imports._public(job) | {
            'source_import_id': job['source_import_id'],
            'outputs': list(job.get('outputs', [])),
            'selection': dict(job.get('selection', {})) | {'include_images': _image_choice(job)},
            'can_cancel': job['state'] == 'preparing',
        }

    def _source(self, actor_id, project_id):
        return self._bound_source(self._authorized_project(actor_id, project_id))

    def _authorized_project(self, actor_id, project_id):
        # A ready project can be exported by another administrator. Ownership of
        # the original import receipt is not the authority for the project.
        with self.runtime.project_work() as work:
            return ProjectsService._project(work.projects, actor_id, project_id, admin=True)

    def _bound_source(self, project):
        return self._bound_source_receipt(project)[0]

    def _bound_source_receipt(self, project):
        # Callers authorize the project and resource before selecting a bound import.
        project_id = project.id
        identity = project.metadata.get('_game_assets_import')
        public = project.public()
        if not identity:
            raise GameAssetError('not_found', 'Project has no native game source')
        job = self.imports._load(identity)
        if (job.get('kind') != 'import' or job.get('state') != 'ready'
                or not job.get('project') or job['project']['id'] != project_id):
            raise GameAssetError('not_ready', 'Native project import is not ready')
        directory = self.imports._directory(identity)
        workspace = load_workspace(within(directory, 'workspace'))
        validate_import_binding(job, workspace, project)
        publication = _json(within(directory, 'publication.json'))
        if type(publication) is not dict or set(publication) != {'documents', 'images'}:
            raise GameAssetError('lineage', 'Native publication mappings are invalid')
        documents = {item['document_path'] for item in workspace.manifest['assets'] if item['kind'] == 'dialogue'}
        images = {frame['image_path'] for item in workspace.manifest['assets'] if item['kind'] == 'image' for frame in item['frames']}
        if (type(publication['documents']) is not dict or type(publication['images']) is not dict
                or set(publication['documents']) != documents or set(publication['images']) != images):
            raise GameAssetError('lineage', 'Native publication differs from its source workspace')
        if len(set(publication['documents'].values())) != len(documents):
            raise GameAssetError('lineage', 'Native scenarios share a project document')
        graphics = set()
        for key in publication['documents'].values():
            member_name(key)
        for link in publication['images'].values():
            if (type(link) is not dict or set(link) != {'graphic_id', 'source_version_id'}
                    or any(type(value) is not str or not value for value in link.values())
                    or link['graphic_id'] in graphics):
                raise GameAssetError('lineage', 'Native image publication identities are invalid')
            graphics.add(link['graphic_id'])
        return (public, identity, workspace, publication), job

    def application_plan(self, actor_id, project_id):
        """Expose only frozen relative destinations and original file evidence.

        Local-library provenance supplies the original subdirectory mapping.
        Reading this plan never opens an installation or confers write access;
        the browser must separately obtain a user-selected directory capability.
        """
        return self._source_and_plan(actor_id, project_id)[1]

    def _source_and_plan(self, actor_id, project_id):
        # Both views must describe the very same authorized import receipt.
        # Keep this local to a single check, never across worker/publication boundaries.
        self.imports.authorize(actor_id, project_id)
        bound, job = self._bound_source_receipt(self._authorized_project(actor_id, project_id))
        _, source_id, workspace, _ = bound
        sources = workspace.manifest['sources']
        transport = job.get('source_transport', 'browser')
        if transport == 'library':
            from .game_library import GameLibrary
            try:
                local = GameLibrary.validate_source(job)
            except GameAssetError as error:
                raise GameAssetError('lineage', 'Native application local source evidence is invalid') from error
            paths = {item['name']: item['relative_path'] for item in local['files']}
        elif transport == 'browser':
            paths = {item['name']: item['name'] for item in sources}
        else:
            raise GameAssetError('lineage', 'Native application source transport is invalid')
        result = {'schema_version': 1, 'project_id': project_id, 'source_import_id': source_id,
                  'files': _application_files(sources, paths)}
        return bound, result | {'fingerprint': _digest(result)}

    def prepare(self, actor_id, project_id, operation_id, *, include_images):
        self.imports.authorize(actor_id, project_id)
        _include_images(include_images)
        directory = self.imports._directory(operation_id)
        with self.imports.lock:
            if directory.exists():
                existing = self.imports._owned(actor_id, operation_id)
                if existing.get('kind') != 'export' or existing['project']['id'] != project_id:
                    raise GameAssetError('conflict', 'Operation ID belongs to another native operation')
                if _image_choice(existing) != include_images:
                    raise GameAssetError('conflict', 'Operation ID already freezes another image selection')
                return self._public(existing)
            project, source_id, _, _ = self._source(actor_id, project_id)
            if len(self.imports.running) >= 2:
                raise GameAssetError('limit', 'Two native operations are already active; wait for completion')
            directory.mkdir()
            job = {'import_id': operation_id, 'actor_id': actor_id, 'kind': 'export',
                   'source_import_id': source_id, 'project': project, 'state': 'preparing',
                   'progress': {'phase': 'snapshot', 'done': 0, 'total': 1},
                   'include_images': include_images, 'selection': {'include_images': include_images},
                   'outputs': [], 'error': None, 'created_at': time()}
            self.imports._save(job)
            self.imports.running.add(operation_id)
            try:
                self.imports.pool.submit(self._run, operation_id)
            except BaseException as error:
                self.imports._failed(job, error)
                raise
            return self._public(job)

    def _state(self, work, actor_id, project_id, source_id, publication, *, context, include_images=True):
        _include_images(include_images)
        project = ProjectsService._project(work.projects, actor_id, project_id, admin=True)
        if project.metadata.get('_game_assets_import') != source_id:
            raise GameAssetError('conflict', 'Native project lineage changed during export')
        if native_context(project.metadata) != context:
            raise GameAssetError('lineage', 'Native project language binding changed during export')
        target_locale = context.target_locale
        state = {'project': [project_id, project.folder, source_id,
                             context.source_locale, target_locale],
                 'import_kinds': list(native_import_kinds(self.imports._load(source_id)['intent'])),
                 'documents': [], 'images': []}
        budget = 0
        for path, file_key in sorted(publication['documents'].items()):
            row = work.connection.execute('SELECT id FROM documents WHERE project_id=? AND file_key=?',
                                          (project_id, file_key)).fetchone()
            document_id = row['id'] if row else None
            entries = []
            if document_id is not None:
                for entry in work.connection.execute('''SELECT id,unit_id,source_text,target_text,speaker,unit_order,revision
                    FROM translator_editor_entries WHERE document_id=? ORDER BY unit_id,id''', (document_id,)):
                    entry = dict(entry)
                    budget += sum(len((entry[key] or '').encode('utf-8')) for key in ('source_text', 'target_text'))
                    if budget > _TEXT_LIMIT:
                        raise GameAssetError('limit', 'Native dialogue snapshot exceeds 256 MiB')
                    entries.append(entry)
            state['documents'].append({'path': path, 'file_key': file_key, 'document_id': document_id, 'entries': entries})
        # Ignored graphic changes must neither invalidate a text-only snapshot
        # nor query image metadata/blobs (purged or invalid approved PNGs included).
        for path, link in sorted(publication['images'].items()) if include_images else ():
            graphic = work.connection.execute('''SELECT id,revision,current_source_version_id,archived,purged
                FROM project_graphics WHERE project_id=? AND id=?''', (project_id, link['graphic_id'])).fetchone()
            if not graphic or graphic['purged']:
                raise GameAssetError('gone', 'An imported native graphic was removed or purged')
            source = work.connection.execute('''SELECT id,kind,sha256,width,height,blob_id FROM project_graphic_versions
                WHERE project_id=? AND graphic_id=? AND id=?''',
                (project_id, link['graphic_id'], link['source_version_id'])).fetchone()
            if not source or source['kind'] != 'source':
                raise GameAssetError('lineage', 'Native graphic source evidence is unavailable')
            localization = work.connection.execute('''SELECT id,revision,current_version_id,approved_version_id,status
                FROM project_graphic_localizations WHERE project_id=? AND graphic_id=? AND locale=?''',
                (project_id, link['graphic_id'], target_locale)).fetchone()
            approved_id = localization['approved_version_id'] if localization else None
            approved = work.connection.execute('''SELECT id,kind,locale,source_version_id,blob_id,sha256,size,mime,width,height,
                review_state,review_revision FROM project_graphic_versions WHERE project_id=? AND graphic_id=? AND id=?''',
                (project_id, link['graphic_id'], approved_id)).fetchone() if approved_id else None
            if approved_id and not approved:
                raise GameAssetError('lineage', 'Approved graphic version evidence is unavailable')
            state['images'].append({'path': path, 'link': link, 'graphic': dict(graphic),
                                    'source': dict(source), 'localization': dict(localization) if localization else None,
                                    'approved': dict(approved) if approved else None})
        return state

    def _capture(self, job, workspace, publication, directory):
        include_images = _image_choice(job)
        guard = self.imports._guard(job)
        guard()
        with self.runtime.project_work() as work:
            state = self._state(work, job['actor_id'], job['project']['id'], job['source_import_id'], publication,
                                context=workspace.native_context, include_images=include_images)
        spool = within(directory, 'snapshot-files')
        spool.mkdir(exist_ok=True)
        replacements = {'documents': {}, 'images': {}}
        document_assets = {item['document_path']: item for item in workspace.manifest['assets'] if item['kind'] == 'dialogue'}
        image_frames = {frame['image_path']: frame for item in workspace.manifest['assets'] if item['kind'] == 'image' for frame in item['frames']}
        selection = {'include_images': include_images, 'translated_units': 0, 'localized_frames': 0,
                     'original_frames': len(image_frames)}
        def save(kind, path, data):
            guard()
            filename = sha256((kind + '\0' + path).encode('utf-8')).hexdigest() + '.bin'
            destination = within(spool, filename)
            temporary = destination.with_suffix('.pending')
            with temporary.open('wb') as output:
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, destination)
            replacements[kind][path] = {'path': 'snapshot-files/' + filename,
                                        'sha256': sha256(data).hexdigest(), 'size': len(data)}
        for document in state['documents']:
            guard()
            asset = document_assets[document['path']]
            raw_path = within(workspace.root, asset['document_path'])
            if not raw_path.is_file():
                raise GameAssetError('source_missing', 'An immutable native scenario stored by this project is missing')
            if raw_path.stat().st_size > 64 * 1024**2:
                raise GameAssetError('limit', 'Native scenario exceeds 64 MiB')
            raw = raw_path.read_bytes()
            if sha256(raw).hexdigest() != asset['native_sha256']:
                raise GameAssetError('original_changed', 'Immutable native scenario was modified')
            ref = asset['codec']
            reference = CodecRef(**ref)
            _format_pin(self.runtime.templates.registry, reference)
            baseline = _parse_document(self.runtime.templates.registry, reference, raw, asset['member_name'])
            rows = document['entries']
            # Unopened scenarios have no editor rows yet. Their native source is
            # retained, while partial or altered initialized scenarios fail closed.
            if not rows:
                continue
            keyed = {row['unit_id']: row for row in rows}
            if len(keyed) != len(rows) or set(keyed) != {unit.key for unit in baseline.units}:
                raise GameAssetError('document_identity', 'Editor scenario rows differ from the native unit range')
            translations = {}
            for unit in baseline.units:
                entry = keyed[unit.key]
                if entry['source_text'] != unit.source or entry['speaker'] != unit.speaker:
                    raise GameAssetError('source_changed', 'Editor source differs from its original native dialogue')
                if entry['target_text'] is not None:
                    translations[unit.key] = entry['target_text']
                    selection['translated_units'] += 1
            if translations:
                rendered = _render_document(self.runtime.templates.registry, reference, baseline, translations, asset['member_name'])
                if rendered != raw:
                    save('documents', document['path'], rendered)
        for frame in state['images']:
            guard()
            expected = image_frames[frame['path']]
            source = frame['source']
            if (source['sha256'] != expected['png_sha256'] or
                    (source['width'], source['height']) != (expected['width'], expected['height'])):
                raise GameAssetError('lineage', 'Native graphic source differs from its published frame')
            approved = frame['approved']
            if (not approved or frame['graphic']['archived']
                    or frame['graphic']['current_source_version_id'] != frame['link']['source_version_id']
                    or approved['source_version_id'] != frame['link']['source_version_id']
                    or approved['review_state'] != 'approved' or not approved['blob_id']):
                continue
            if (approved['kind'] != 'localized' or approved['locale'] != state['project'][4]
                    or approved['mime'] != 'image/png'
                    or (approved['width'], approved['height']) != (expected['width'], expected['height'])):
                raise GameAssetError('image', 'Approved native localization must be PNG with original frame dimensions')
            with self.runtime.project_work() as work:
                ProjectsService._project(work.projects, job['actor_id'], job['project']['id'], admin=True)
                blob = work.connection.execute('SELECT content,size,sha256 FROM project_graphic_blobs WHERE project_id=? AND id=?',
                                               (job['project']['id'], approved['blob_id'])).fetchone()
                if not blob:
                    raise GameAssetError('gone', 'Approved image bytes were purged during export')
                data = blob['content']
            if (type(data) is not bytes or len(data) != approved['size'] or
                    blob['size'] != approved['size'] or blob['sha256'] != approved['sha256']
                    or sha256(data).hexdigest() != approved['sha256']):
                raise GameAssetError('image', 'Approved image bytes differ from their immutable evidence')
            save('images', frame['path'], data)
            selection['localized_frames'] += 1
            selection['original_frames'] -= 1
        snapshot = {'witness': _digest(state), 'publication_hash': _digest(publication),
                    'include_images': include_images,
                    'import_kinds': state['import_kinds'],
                    'manifest_hash': _digest(workspace.manifest), 'replacements': replacements, 'selection': selection,
                    'empty_unit_keys': _empty_keys(state, replacements['documents'])}
        from .native_preview_exports import freeze
        if include_images and replacements['images'] and hasattr(self.runtime,'native_graphic_previews'):
            preparations = freeze(self.runtime.native_graphic_previews,workspace,state,replacements['images'],directory,
                                  job['project']['id'],job['source_import_id'],guard)
            if preparations:
                snapshot['native_image_preparations'] = preparations
        guard()
        _atomic(within(directory, 'snapshot.json'), snapshot)
        return snapshot

    def _restore(self, directory, snapshot):
        result = {}
        for kind in ('documents', 'images'):
            result[kind] = {}
            for key, value in snapshot['replacements'][kind].items():
                path = within(directory, value['path'])
                if (not path.is_file() or path.stat().st_size != value['size'] or
                        _hash(path) != value['sha256']):
                    raise GameAssetError('snapshot_changed', 'Frozen native replacement data was modified')
                result[kind][key] = path
        return result

    def _commit_evidence(self, directory, workspace, snapshot):
        evidence = _json(within(directory, 'commit.json'))
        if (type(evidence) is not dict or set(evidence) != {'api_version', 'snapshot_hash', 'outputs'}
                or type(evidence['api_version']) is not int or evidence['api_version'] != 1
                or evidence['snapshot_hash'] != _digest(snapshot) or type(evidence['outputs']) is not list
                or len(evidence['outputs']) != len(workspace.manifest['sources'])):
            raise GameAssetError('lineage', 'Native publication evidence is invalid')
        expected = {source['name'] for source in workspace.manifest['sources']}
        names = set()
        for output in evidence['outputs']:
            if (type(output) is not dict or set(output) != {'name', 'size', 'sha256'}
                    or type(output['name']) is not str or output['name'] not in expected or output['name'] in names
                    or type(output['size']) is not int or not 0 < output['size'] <= MAX_ARCHIVE_BYTES
                    or type(output['sha256']) is not str or re.fullmatch(r'[a-f0-9]{64}', output['sha256']) is None):
                raise GameAssetError('lineage', 'Native output evidence is invalid')
            member_name(output['name'])
            names.add(output['name'])
        if names != expected:
            raise GameAssetError('lineage', 'Native output evidence omits a source archive')
        return evidence

    def _verify_outputs(self, directory, outputs, guard):
        if not directory.is_dir():
            raise GameAssetError('lineage', 'Native publication directory is missing')
        expected, found = {item['name'] for item in outputs}, set()
        for path in directory.rglob('*'):
            if path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction()):
                raise GameAssetError('path', 'Native publication contains linked paths')
            if path.is_file():
                found.add(path.relative_to(directory).as_posix())
        if found != expected:
            raise GameAssetError('lineage', 'Native publication has unknown or missing files')
        for item in outputs:
            path = within(directory, item['name'])
            if path.stat().st_size != item['size']:
                raise GameAssetError('output_changed', 'Native publication size differs from its evidence')
            digest = sha256()
            with path.open('rb') as source:
                while chunk := source.read(1024 * 1024):
                    guard()
                    digest.update(chunk)
            if digest.hexdigest() != item['sha256']:
                raise GameAssetError('output_changed', 'Native publication bytes differ from their evidence')

    def _publish(self, job, source_id, publication, snapshot, directory, outputs):
        include_images = _snapshot_choice(snapshot, job)
        staging, delivery = within(directory, 'staged-delivery'), within(directory, 'delivery')
        guard = self.imports._guard(job)
        # The sealed evidence precedes the directory rename. A restart after
        # that rename can validate the same frozen delivery and finish its
        # receipt; it never overwrites or blindly adopts an existing directory.
        self._verify_outputs(delivery if delivery.exists() else staging, outputs, guard)
        _, current_id, current_workspace, current_publication = self._source(job['actor_id'], job['project']['id'])
        if (current_id != source_id or _digest(current_workspace.manifest) != snapshot['manifest_hash']
                or _digest(current_publication) != snapshot['publication_hash']):
            raise GameAssetError('lineage', 'Native binding changed before export publication')
        with self.runtime.project_work(write=True) as work:
            current = self._state(work, job['actor_id'], job['project']['id'], source_id, publication,
                                  context=current_workspace.native_context, include_images=include_images)
            if _digest(current) != snapshot['witness']:
                raise GameAssetError('conflict', 'Project changed during export; prepare a new operation')
            # Cancel and the final publication decision have one lock order.
            # A ready receipt means all codec and output verification work is
            # over; a cancellation that wins first cannot be overwritten here.
            with self.imports.lock:
                guard()
                if not delivery.exists():
                    os.replace(staging, delivery)
                job.update(state='ready', outputs=outputs, selection=snapshot['selection'],
                           progress={'phase': 'complete', 'done': len(outputs), 'total': len(outputs)})
                self.imports._save(job)
                work.commit()

    def _run(self, operation_id):
        job = self.imports._load(operation_id)
        directory = self.imports._directory(operation_id)
        guard = self.imports._guard(job)
        scope = Invocation(project_id=job['project']['id'], actor_id=job['actor_id'], request_id=operation_id,
                           surface='game_asset_export', readonly=True, cancellation=Cancellation(guard))
        try:
            with invocation_scope(scope):
                self._run_scoped(job, directory, guard)
        except BaseException as error:
            if not self.imports._pause_for_shutdown(job, error, 'preparing'):
                self.imports._failed(job, error, native_worker=False)
        finally:
            self.imports._worker_finished(operation_id)

    def _run_scoped(self, job, directory, guard):
        guard()
        _, source_id, workspace, publication = self._source(job['actor_id'], job['project']['id'])
        if source_id != job['source_import_id']:
            raise GameAssetError('conflict', 'Native source was replaced before export')
        for source in workspace.manifest['sources']:
            if not within(workspace.root, source['original_path']).is_file():
                raise GameAssetError('source_missing', 'An immutable native archive stored by this project is missing')
        snapshot_path = within(directory, 'snapshot.json')
        snapshot = _json(snapshot_path) if snapshot_path.exists() else self._capture(job, workspace, publication, directory)
        include_images = _snapshot_choice(snapshot, job)
        if snapshot['publication_hash'] != _digest(publication) or snapshot['manifest_hash'] != _digest(workspace.manifest):
            raise GameAssetError('lineage', 'Native source lineage changed during export')
        with self.runtime.project_work() as work:
            current = self._state(work, job['actor_id'], job['project']['id'], source_id, publication,
                                  context=workspace.native_context, include_images=include_images)
        if snapshot['witness'] != _digest(current):
            raise GameAssetError('conflict', 'Project revisions changed after the native snapshot was frozen')
        empty_unit_keys = snapshot.get('empty_unit_keys', {})
        if empty_unit_keys != _empty_keys(current, snapshot['replacements']['documents']):
            raise GameAssetError('snapshot_changed', 'Empty unit evidence differs from the frozen project revisions')
        replacements = self._restore(directory, snapshot)
        from .native_preview_exports import restore
        from .native_preview_policy import requires_tokyo_short_png_profile
        if (replacements['images'] and requires_tokyo_short_png_profile(workspace)
                and not snapshot.get('native_image_preparations')):
            raise GameAssetError('image_preview_scope', 'The accepted fixed-length PNG preview is missing')
        preparations = snapshot.get('native_image_preparations', {})
        if preparations and (not include_images or not hasattr(self.runtime,'native_graphic_previews')):
            raise GameAssetError('snapshot_changed','Native image compatibility evidence is unavailable')
        frozen_images = restore(self.runtime.native_graphic_previews,workspace,current,replacements['images'],
                               preparations,directory,job['project']['id'],source_id) if preparations else {}
        staging = within(directory, 'staged-delivery')
        delivery = within(directory, 'delivery')
        evidence_path = within(directory, 'commit.json')
        if evidence_path.exists():
            evidence = self._commit_evidence(directory, workspace, snapshot)
            if delivery.exists() or staging.exists():
                self._publish(job, source_id, publication, snapshot, directory, evidence['outputs'])
                return
        elif delivery.exists():
            raise GameAssetError('lineage', 'Native delivery has no durable publication evidence')
        if staging.exists():
            # Recovery repacks the same frozen inputs. Resolve and verify this
            # exact job-owned target before removing interrupted staging.
            if not staging.resolve().is_relative_to(directory.resolve()):
                raise GameAssetError('path', 'Export staging escaped its operation directory')
            shutil.rmtree(staging)
        result = export_workspace(workspace.root, staging, self.runtime.game_assets,
            self.runtime.templates.registry, document_replacements=replacements['documents'],
            image_replacements=replacements['images'], image_preparations=frozen_images, empty_unit_keys=empty_unit_keys,
            progress=self.imports._progress(job), cancel=guard)
        outputs = [{key: source[key] for key in ('name', 'size', 'sha256')} for source in result.manifest['sources']]
        _atomic(evidence_path, {'api_version': 1, 'snapshot_hash': _digest(snapshot), 'outputs': outputs})
        guard()
        self._publish(job, source_id, publication, snapshot, directory, outputs)

    def _owned(self, actor_id, project_id, operation_id):
        """Read-only authorization used before parsing a cancellation body."""
        self.imports.authorize(actor_id, project_id)
        with self.imports.lock:
            job = self.imports._owned(actor_id, operation_id)
            if job.get('kind') != 'export' or (job.get('project') or {}).get('id') != project_id:
                raise GameAssetError('not_found', 'Native export not found')
            return job

    def cancel(self, actor_id, project_id, operation_id):
        """Durably stop preparation; terminal cancellation acknowledges worker exit.

        This never creates an operation or removes immutable import originals.
        A ready/failed export is returned unchanged. Pending cancellation after
        restart settles without admitting or resuming its old codec work.
        """
        with self.imports.lock:
            job = self._owned(actor_id, project_id, operation_id)
            if job['state'] == 'preparing':
                job.update(state='cancelling', error=None)
                self.imports._save(job)
            if job['state'] in ('cancelling', 'cancelled'):
                self.imports.cancel_requests.add(operation_id)
                job = self.imports._settle_cancel(job)
            return self._public(job)

    def status(self, actor_id, operation_id):
        with self.imports.lock:
            job = self.imports._owned(actor_id, operation_id)
            if job.get('kind') != 'export':
                raise GameAssetError('not_found', 'Native export not found')
            job = self.imports._settle_cancel(job)
            if (job['state'] == 'preparing' and operation_id not in self.imports.running
                    and not self.runtime.closing.is_set()):
                self.imports.running.add(operation_id)
                self.imports.pool.submit(self._run, operation_id)
            return self._public(job)

    def failure_code(self, actor_id, project_id, operation_id):
        """Read a failed child's cause without admitting or resuming any work.

        status() intentionally resumes an orphaned preparation. Diagnostics must
        use this separate read-only projection instead, including for old jobs.
        """
        self.imports.authorize(actor_id, project_id)
        with self.imports.lock:
            job = self.imports._owned(actor_id, operation_id)
            if job.get('kind') != 'export' or (job.get('project') or {}).get('id') != project_id:
                raise GameAssetError('not_found', 'Native export not found')
            error = job.get('error')
            return error.get('code') if job.get('state') == 'failed' and type(error) is dict else None

    def diagnostics(self, actor_id, project_id, operation_id):
        """Owned bounded failure details; never resume or prepare an export."""
        from .native_failure_details import project_failure
        with self.imports.lock:
            job = self._owned(actor_id, project_id, operation_id)
            return project_failure(self.runtime, job, operation_id, project_id)

    def _ready_job(self, actor_id, project_id, operation_id):
        self.imports.authorize(actor_id, project_id)
        job = self.imports._owned(actor_id, operation_id)
        if (job.get('kind') != 'export' or job['project']['id'] != project_id
                or job['state'] != 'ready'):
            raise GameAssetError('not_found', 'Native export file not found')
        return job

    def file(self, actor_id, project_id, operation_id, name):
        job = self._ready_job(actor_id, project_id, operation_id)
        selected = next((item for item in job.get('outputs', []) if item['name'] == name), None)
        if not selected:
            raise GameAssetError('not_found', 'Native export file not found')
        member_name(name)
        path = within(self.imports._directory(operation_id), 'delivery', name)
        if not path.is_file() or path.stat().st_size != selected['size'] or _hash(path) != selected['sha256']:
            raise GameAssetError('output_changed', 'Native delivery differs from its verified receipt')
        return path, dict(selected)

    @staticmethod
    def _bundle_outputs(job):
        outputs = job.get('outputs')
        if type(outputs) is not list or not 1 <= len(outputs) <= MAX_GAME_SOURCES:
            raise GameAssetError('limit', 'Native ZIP has an invalid source count')
        names, copied, total, overhead = set(), [], 0, 1024
        for item in outputs:
            if (type(item) is not dict or set(item) != {'name', 'size', 'sha256'}
                    or type(item['size']) is not int or not 0 < item['size'] <= MAX_ARCHIVE_BYTES
                    or type(item['sha256']) is not str or re.fullmatch(r'[a-f0-9]{64}', item['sha256']) is None):
                raise GameAssetError('lineage', 'Native ZIP output evidence is invalid')
            try:
                name = member_name(item['name'])
            except (GameAssetError, UnicodeError) as error:
                raise GameAssetError('lineage', 'Native ZIP requires portable source names') from error
            portable = unicodedata.normalize('NFC', name).casefold()
            if portable in names:
                raise GameAssetError('lineage', 'Native ZIP source names collide on portable filesystems')
            names.add(portable)
            copied.append(dict(item))
            total += item['size']
            # Fresh ZipInfo records contain no arbitrary comments/extra fields.
            # This covers local/central headers, UTF-8 names, ZIP64 size/offset
            # fields and end records, including the forced local ZIP64 header.
            overhead += 256 + 2 * len(name.encode('utf-8'))
        for name in names:
            parts = name.split('/')
            if any('/'.join(parts[:i]) in names for i in range(1, len(parts))):
                raise GameAssetError('lineage', 'Native ZIP source files collide with a parent directory')
        if total > MAX_ARCHIVE_BYTES:
            raise GameAssetError('limit', 'Native ZIP exceeds its aggregate archive byte budget')
        return tuple(copied), total + overhead

    def bundle(self, actor_id, project_id, operation_id):
        """Build a caller-owned ZIP spool from immutable ready native outputs.

        The stream owns its per-operation admission until close. Bytes are
        copied once in bounded chunks, with receipt hashes checked before any
        HTTP response can expose the result. No project manifest is inserted.
        """
        job = self._ready_job(actor_id, project_id, operation_id)
        outputs, maximum = self._bundle_outputs(job)
        directory = self.imports._directory(operation_id)
        admission = object()
        with self.imports.lock:
            if operation_id in self._bundles:
                raise GameAssetError('conflict', 'This native ZIP download is already being prepared or delivered')
            self._bundles[operation_id] = admission

        def release():
            with self.imports.lock:
                # Even an interrupted spool constructor/destructor must never
                # release a later caller's admission for this operation.
                if self._bundles.get(operation_id) is admission:
                    self._bundles.pop(operation_id)

        output = None
        try:
            if shutil.disk_usage(directory).free < maximum + _RESERVE:
                raise GameAssetError('disk_space', 'Insufficient free space to prepare the native ZIP safely')
            output = _BundleFile(directory, maximum, release)
            guard = self.imports._guard(job)
            with ZipFile(output, 'w', compression=ZIP_STORED, allowZip64=True) as archive:
                for item in outputs:
                    guard()
                    try:
                        path = within(directory, 'delivery', item['name'])
                    except ValueError as error:
                        raise GameAssetError('path', 'Native ZIP source path is unavailable or linked') from error
                    if not path.is_file() or path.stat().st_size != item['size']:
                        raise GameAssetError('output_changed', 'Native ZIP source differs from its verified receipt')
                    info = ZipInfo(item['name'], date_time=(1980, 1, 1, 0, 0, 0))
                    info.compress_type = ZIP_STORED
                    info.file_size = item['size']
                    info.create_system = 3
                    info.external_attr = 0o100644 << 16
                    digest, copied = sha256(), 0
                    with path.open('rb') as source, archive.open(info, 'w', force_zip64=True) as target:
                        while data := source.read(min(_BUNDLE_CHUNK, item['size'] + 1 - copied)):
                            guard()
                            copied += len(data)
                            if copied > item['size']:
                                raise GameAssetError('output_changed', 'Native ZIP source grew beyond its receipt')
                            if shutil.disk_usage(directory).free < _RESERVE + len(data):
                                raise GameAssetError('disk_space', 'Native ZIP preparation would consume the disk reserve')
                            digest.update(data)
                            target.write(data)
                    if copied != item['size'] or digest.hexdigest() != item['sha256']:
                        raise GameAssetError('output_changed', 'Native ZIP source bytes differ from their verified receipt')
            current = self._ready_job(actor_id, project_id, operation_id)
            if current.get('outputs') != list(outputs):
                raise GameAssetError('output_changed', 'Native export evidence changed during ZIP preparation')
            size = output.tell()
            output.seek(0)
            return output, {'size': size, 'file_count': len(outputs)}
        except BaseException:
            if output is not None:
                output.close()
            else:
                release()
            raise
