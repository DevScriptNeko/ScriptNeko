"""Durable, authorized native import/export jobs composed with normal projects.

The codec/workspace layer knows no Flask or application tables. This adapter
owns the bridge to recipes, document files and existing graphic versions.
"""
from concurrent.futures import ThreadPoolExecutor
from collections import deque
from contextlib import ExitStack, nullcontext
from dataclasses import asdict
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import re
import shutil
import sqlite3
from threading import Condition, Lock, RLock
from time import monotonic

from scriptneko.game_assets.contracts import GameAssetError, configuration, profile_to_dict
from scriptneko.game_assets.workspace import (create_workspace, inspect_sources, load_workspace,
                                              profile_capabilities, validate_profile_context, _format_pin,
                                              _PROJECT_NATIVE_SUFFIX)
from scriptneko.game_assets.import_scope import ALL_IMPORT_KINDS, native_import_kinds
from scriptneko.paths import within
from scriptneko.game_library.paths import GameLibraryPathError, read_scope
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.projects import ProjectsService, ProjectError
from .native_game_binding import native_context, validate_import_binding, validate_project_context
from . import native_graphic_capacity, native_blob_preload
from .persistence.sqlite import keep_wal_open
from .persistence.project_graphics import native_graphics_writer

_ID = re.compile(r'[a-f0-9]{32}\Z')
_CHUNK = 1024 * 1024
_LOG = logging.getLogger(__name__)


def _document_snapshot(document, recipe_name):
    return json.dumps({'units': [asdict(u) for u in document.units], 'choices': {}, 'revisions': {},
                       'recipe_name': recipe_name}, ensure_ascii=False)


def _document_budget():
    free = native_graphic_capacity._available_memory()
    if free is None or free < 2 * 1024**3:
        return 0
    return (64 if free >= 6 * 1024**3 else 8) * 1024**2


def _atomic(path, value):
    raw = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')
    if len(raw) > 64 * 1024**2:
        raise GameAssetError('limit', 'Native job metadata exceeds 64 MiB')
    temporary = path.with_suffix('.pending')
    with temporary.open('wb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _hash(path):
    digest = sha256()
    with path.open('rb') as stream:
        while chunk := stream.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


class GameAssetProjects:
    def __init__(self, runtime):
        self.runtime = runtime
        self.root = runtime.paths.root / 'game_assets'
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = RLock()
        self.changed = Condition(self.lock)
        self.pool = runtime.executor(1)
        self.running = set()
        self.cancel_requests = set()
        self.cleaning = set()
        from .native_game_uploads import NativeGameUploads
        self.uploads = NativeGameUploads(self)
        self._migrate_import_scopes()
        # File-only journal clients have no graphic storage to recover.
        if getattr(runtime, 'project_graphics', None) is not None:
            try:
                native_blob_preload.reclaim_missing_journals(runtime, self.root)
            except (sqlite3.Error, OSError, ValueError):
                _LOG.exception('native_blob_recovery_failed')

    def _migrate_import_scopes(self):
        """One-time metadata migration: historical imports always selected both.

        No native bytes, workspace, profile or publication is changed. Malformed
        records stay unavailable rather than preventing unrelated app startup.
        """
        for directory in sorted(self.root.iterdir()):
            if not _ID.fullmatch(directory.name) or not directory.is_dir():
                continue
            try:
                job = self._load(directory.name)
                if job['kind'] != 'import':
                    continue
                if job.get('preloaded_graphics') and job['state'] != 'ready':
                    try:
                        native_blob_preload.reclaim(self.runtime, job)
                    except Exception:
                        _LOG.exception('native_blob_cleanup_failed operation=%s', directory.name)
                intent = job.get('intent')
                if type(intent) is not dict:
                    raise GameAssetError('lineage', 'Native import intent is invalid')
                if 'import_kinds' not in intent:
                    intent['import_kinds'] = list(ALL_IMPORT_KINDS)
                    if type(job.get('inspection')) is dict:
                        job['inspection']['import_kinds'] = list(ALL_IMPORT_KINDS)
                    self._save(job)
                    _LOG.info('native_import_scope_migrated operation=%s', directory.name)
                native_import_kinds(intent)
            except (GameAssetError, OSError, ValueError):
                _LOG.warning('native_import_scope_migration_unavailable operation=%s', directory.name)

    def authorize(self, actor_id, project_id=None):
        with self.runtime.project_work() as work:
            if project_id is not None:
                return ProjectsService._project(work.projects, actor_id, project_id, admin=True)
            ProjectsService._actor(work.projects, actor_id, admin=True)

    def launch_directory(self, actor_id, project_id) -> Path | None:
        """Private native-picker hint from this installation's original import.

        Browser uploads and portable project packages carry no machine path.
        Stale provenance merely removes this optional hint; it never grants
        launch authority, discovers an executable or opens source game files.
        Authorization errors must propagate before any provenance is read.
        """
        with self.runtime.project_work() as work:
            project = ProjectsService._project(work.projects, actor_id, project_id, admin=True)
        identity = project.metadata.get('_game_assets_import')
        if not identity:
            return None
        from .game_library import GameLibrary
        from scriptneko.game_library.paths import GameLibraryPathError, validated_local_root
        try:
            job = self._load(identity)
            if job['kind'] != 'import' or job['state'] != 'ready':
                return None
            validate_project_context(job, project)
            if job.get('source_transport', 'browser') != 'library':
                return None
            source = GameLibrary.validate_source(job)
            return validated_local_root(source['root'])
        except (GameAssetError, GameLibraryPathError, OSError, KeyError, TypeError):
            return None

    def _directory(self, identity):
        if type(identity) is not str or not _ID.fullmatch(identity):
            raise GameAssetError('invalid', 'Canonical native operation ID required')
        return within(self.root, identity)

    def _load(self, identity):
        # On Windows replacement can race both path resolution and an open read handle.
        with self.lock:
            path = within(self._directory(identity), 'job.json')
            if not path.is_file():
                raise GameAssetError('not_found', 'Native operation not found')
            with path.open('rb') as stream:
                size = os.fstat(stream.fileno()).st_size
                if size > 64 * 1024**2:
                    raise GameAssetError('limit', 'Native operation metadata exceeds limit')
                raw = stream.read(size + 1)
        if len(raw) != size:
            raise GameAssetError('unavailable', 'Native operation metadata changed while reading')
        try:
            job = json.loads(raw.decode('utf-8'))
        except (ValueError, UnicodeError) as error:
            raise GameAssetError('unavailable', 'Native operation metadata is unreadable') from error
        if (type(job) is not dict or job.get('import_id') != identity or type(job.get('actor_id')) is not int
                or job['actor_id'] < 1 or job.get('kind') not in ('import', 'export')
                or job.get('state') not in ('receiving', 'preparing', 'ready', 'failed', 'cancelling', 'cancelled')
                or any(key in job and type(job[key]) is not bool
                       for key in ('publication_started', 'cancel_cleanup_complete', 'preloaded_graphics'))):
            raise GameAssetError('unavailable', 'Native operation metadata is invalid')
        return job

    def _save(self, job):
        with self.changed:
            path = within(self._directory(job['import_id']), 'job.json')
            if job['kind'] in ('import', 'export') and path.is_file():
                current = self._load(job['import_id'])
                # Workers retain private snapshots between codec calls. A
                # progress/failure/seal write must never undo an accepted stop
                # or the irreversible publication boundary.
                if job['kind'] == 'import' and current.get('publication_started'):
                    job['publication_started'] = True
                if current['state'] in ('cancelling', 'cancelled'):
                    if (job['state'] not in ('cancelling', 'cancelled')
                            or current['state'] == 'cancelled' and job['state'] != 'cancelled'):
                        job.clear()
                        job.update(current)
                        raise GameAssetError('cancelled', 'Native import was cancelled')
                    state = job['state']
                    cleaned = job.get('cancel_cleanup_complete', False)
                    job.clear()
                    job.update(current, state=state)
                    if cleaned:
                        job['cancel_cleanup_complete'] = True
                job['revision'] = max(job.get('revision', 0), current.get('revision', 0))
            job['revision'] = job.get('revision', 0) + 1
            _atomic(path, job)
            self.changed.notify_all()

    def _active_import(self, identity):
        library = getattr(self.runtime, 'game_library', None)
        return identity in self.running or library is not None and library.is_copying(identity)

    def _settle_cancel(self, job):
        """Called with the owner lock; no worker can still hold private bytes."""
        if job['state'] == 'cancelling' and not self._active_import(job['import_id']):
            job.update(state='cancelled', error=None)
            self._save(job)
        return job

    def _cleanup_cancelled(self, job):
        """Remove only expendable private import data after all writers exit.

        Projects (including empty drafts), project files and installed games
        are outside this directory. Keep job.json as the durable stop receipt.
        A failed cleanup is retried by the next status/cancel observation.
        """
        if job['kind'] != 'import' or job['state'] != 'cancelled':
            return
        identity = job['import_id']
        with self.lock:
            current = self._load(identity)
            if (current['state'] != 'cancelled' or current.get('cancel_cleanup_complete')
                    or self._active_import(identity) or identity in self.cleaning):
                return
            self.cleaning.add(identity)
        try:
            directory = self._directory(identity)
            for candidate in directory.iterdir():
                if (candidate.name not in ('parts', 'inputs', 'workspace')
                        and not re.fullmatch(r'assembling-[a-f0-9]{32}|\.game-import-[A-Za-z0-9_-]+', candidate.name)):
                    continue
                target = within(directory, candidate.name)
                if target.resolve().parent != directory.resolve() or not target.is_dir():
                    raise GameAssetError('conflict', 'Private native cleanup path is invalid')
                shutil.rmtree(target)
            native_blob_preload.reclaim(self.runtime, current)
            with self.lock:
                current = self._load(identity)
                current['cancel_cleanup_complete'] = True
                self._save(current)
        except (GameAssetError, OSError, ValueError, sqlite3.Error):
            _LOG.warning('native_cancel_cleanup_unavailable operation=%s', identity)
        finally:
            with self.changed:
                self.cleaning.discard(identity)
                self.changed.notify_all()

    def _worker_finished(self, identity):
        with self.changed:
            self.running.discard(identity)
            job = self._settle_cancel(self._load(identity))
            self.changed.notify_all()
        self._cleanup_cancelled(job)

    def cancel(self, actor_id, identity):
        with self.lock:
            job = self._owned(actor_id, identity)
            if job['kind'] != 'import':
                raise GameAssetError('not_found', 'Native import not found')
            if job['state'] not in ('cancelling', 'cancelled'):
                if job['state'] in ('ready', 'failed'):
                    return self._public(job)
                if job.get('publication_started'):
                    raise GameAssetError('publication_started', 'Native import is already publishing its results')
                job.update(state='cancelling', error=None)
                self._save(job)
            self.cancel_requests.add(identity)
            job = self._settle_cancel(job)
        self._cleanup_cancelled(job)
        job = self._owned(actor_id, identity)
        return self._public(job)

    def _owned(self, actor_id, identity):
        self.authorize(actor_id)
        job = self._load(identity)
        if job['actor_id'] != actor_id:
            raise GameAssetError('not_found', 'Native operation not found')
        if job.get('project'):
            self.authorize(actor_id, job['project']['id'])
        return job

    def _public(self, job, *, active=None):
        keys = ('import_id', 'state', 'revision', 'progress', 'project', 'files', 'templates', 'error', 'inspection', 'kind', 'outputs')
        if active is None:
            with self.lock:
                active = job['import_id'] in self.running
        requires_upload = (job.get('kind') == 'import' and not active
                           and (job['state'] == 'receiving' or (job['state'] == 'failed' and not job.get('project'))))
        result = {'success': True, **{key: job[key] for key in keys if key in job}, 'requires_upload': requires_upload}
        if job.get('source_transport') == 'library':
            # Local paths and fingerprints are private host capabilities. A
            # browser must never fall back to uploading this operation's data.
            result.update(source_transport='library', requires_upload=False)
        if job['kind'] == 'import':
            intent = job.get('intent', {})
            if any(type(intent.get(key)) is not str for key in ('source_locale', 'target_locale')):
                raise GameAssetError('lineage', 'Native import has no frozen language pair; start a new import operation')
            result.update(source_locale=intent['source_locale'], target_locale=intent['target_locale'])
            result['import_kinds'] = list(native_import_kinds(intent))
            result['can_cancel'] = job['state'] in ('receiving', 'preparing') and not job.get('publication_started', False)
        if 'upload' in job:
            live_local = (job.get('source_transport') == 'library'
                          and job['state'] in ('receiving', 'preparing')
                          and (active or self._active_import(job['import_id'])))
            result['upload'] = self.uploads.local_progress(job) if live_local else self.uploads.public(job)
        return result

    def begin(self, actor_id, values):
        return self.uploads.begin(actor_id, values)

    def part(self, actor_id, identity, source_name, position, data, expected_sha256):
        return self.uploads.part(actor_id, identity, source_name, position, data, expected_sha256)

    def seal(self, actor_id, identity):
        return self.uploads.seal(actor_id, identity)

    def profiles(self, actor_id):
        self.authorize(actor_id)
        from .folder_discovery import profile_kinds
        from scriptneko.game_assets.catalog import ProfileCatalogError, read_profile_catalog, profile_release_metadata
        items = []
        catalogs = {}
        for profile in self.runtime.game_assets.list_profiles():
            pid = profile.profile_id.split(':')[0]
            record = self.runtime.plugins.records.get(pid)
            if pid not in catalogs:
                try:
                    catalogs[pid] = (read_profile_catalog(record) if record else None) or {}
                except ProfileCatalogError:
                    catalogs[pid] = {}
            items.append(profile_to_dict(profile) | profile_release_metadata(
                record, profile.profile_id, profile.version, catalog=catalogs[pid]) | {'plugin_id': pid,
                         'import_kinds': profile_kinds(profile),
                         'availability': profile_capabilities(profile, self.runtime.game_assets, self.runtime.templates.registry)})
        for item in items:
            if (item['profile_id'], item['version']) == ('profile_ward_scene_cubemaps:windows-steam-697650-native-title-and-scene-cubemaps', '1.0.0'):
                item['description'] = item['description'] + ' ' + 'Patch installers support only sky_cube and ToonLit. Export other edits as native files.'
        return {'success': True, 'items': items}

    @staticmethod
    def _recipe_key(ref, extension):
        return sha256(json.dumps([ref.codec_id, ref.version, configuration(ref.config), extension], sort_keys=True,
                                 ensure_ascii=False, separators=(',', ':')).encode('utf-8')).hexdigest()

    def _recipes(self, actor_id, profile, inspection):
        definitions, bindings = {}, {}
        if 'dialogue' not in inspection.import_kinds:
            return [], {}
        rules_by_source = {source.name: source.rules for source in profile.sources}

        def bind(ref, extension):
            stamp = self._recipe_key(ref, extension)
            if stamp not in bindings:
                name = ref.codec_id + ' · ' + ref.version + ' · ' + stamp[:32]
                definitions[name] = {'schema_version': 2, 'name': name, 'description': profile.engine,
                                     'file_extension': extension, 'template_type': ref.codec_id,
                                     'config': configuration(ref.config)}
                bindings[stamp] = name

        for source in inspection.sources:
            # Keep previously assigned explicit templates, including types a
            # selected archive did not happen to contain.
            for rule in rules_by_source[source.name]:
                extension = Path(rule.pattern).suffix.lower()
                if rule.kind == 'dialogue' and extension and not any(c in extension for c in '*?[]'):
                    bind(rule.codec, extension)
            for member, rule in source.bindings:
                if rule is not None and rule.kind == 'dialogue':
                    bind(rule.codec, Path(member.name).suffix.lower() or _PROJECT_NATIVE_SUFFIX)
        if not definitions:
            # A graphics-only project still needs an ordinary valid recipe for
            # later manual dialogue imports; take no implicit built-in parser.
            return [], {}
        with self.runtime.recipe_store.lock:
            identity = sha256((profile.profile_id + '\0' + profile.version).encode()).hexdigest()[:32]
            mapping, files = self.runtime.recipe_store.plan_package(definitions, identity)
            self.authorize(actor_id)
            self.runtime.recipe_store.publish_package(files)
            self.runtime.templates.load_definitions()
        return list(mapping.values()), {stamp: mapping[name] for stamp, name in bindings.items()}

    def _guard(self, job):
        # Decoder workers share a single check interval. Keep the cheap stop
        # checks per call and never advance the clock on a failed check.
        last = [0.0]
        refresh = Lock()
        def check():
            with self.lock:
                if (job['import_id'] in self.cancel_requests or job['state'] in ('cancelling', 'cancelled')):
                    raise GameAssetError('cancelled', 'Native import was cancelled')
            if self.runtime.closing.is_set():
                raise GameAssetError('cancelled', 'Application is stopping; the native operation can be resumed')
            if monotonic() - last[0] >= .5:
                with refresh:
                    with self.lock:
                        if job['import_id'] in self.cancel_requests or self.runtime.closing.is_set():
                            raise GameAssetError('cancelled', 'Native operation was cancelled')
                        if monotonic() - last[0] < .5:
                            return False
                        current = self._load(job['import_id'])
                        if current['state'] in ('cancelling', 'cancelled'):
                            self.cancel_requests.add(job['import_id'])
                            raise GameAssetError('cancelled', 'Native import was cancelled')
                    project = self.authorize(job['actor_id'], job['project']['id'] if job.get('project') else None)
                    if job['kind'] == 'import' and job.get('project'):
                        validate_project_context(job, project)
                    last[0] = monotonic()
            return False
        return check

    def _prepare(self, job, profile):
        actor_id, intent = job['actor_id'], job['intent']
        selected = intent['sources']
        context = native_context(intent)
        kinds = native_import_kinds(intent)
        validate_profile_context(profile, self.runtime.game_assets, context, selected_sources=selected, import_kinds=list(kinds))
        with ExitStack() as stack:
            streams = {name: stack.enter_context(within(self._directory(job['import_id']), 'inputs', name).open('rb')) for name in selected}
            inspection = inspect_sources(streams, profile, self.runtime.game_assets,
                                         context=context, selected_sources=selected, import_kinds=list(kinds),
                                         cancel=self._guard(job))
            job['inspection'] = inspection.public()
        recipes, bindings = self._recipes(actor_id, profile, inspection)
        # Serialize this small metadata commit with cancellation. Otherwise a
        # stop could be acknowledged before an unrecorded empty draft appears.
        with self.lock:
            self._guard(job)()
            self._prepare_project(job, profile, recipes, bindings, context, inspection)

    def _prepare_project(self, job, profile, recipes, bindings, context, inspection):
        actor_id, intent = job['actor_id'], job['intent']
        with self.runtime.project_work() as work:
            ProjectsService._actor(work.projects, actor_id, admin=True)
            existing = work.projects.at_location(intent['folder'])
        if existing is not None:
            if existing.metadata.get('_game_assets_import') != job['import_id']:
                raise GameAssetError('conflict', 'Project folder already belongs to another project')
            if native_context(existing.metadata) != context:
                raise GameAssetError('lineage', 'Project languages differ from the frozen import intent')
            project = existing.public()
        else:
            # Bind ownership in the same project creation commit. A restart
            # after an uncertain commit can recover only this exact operation.
            project = self.runtime.projects.create(actor_id, {'name': intent['name'], 'folder': intent['folder'],
                'status': 'draft', 'engine': self.runtime.plugins.default_provider(), 'templates': recipes,
                'source_locale': intent['source_locale'], 'target_locale': intent['target_locale'], 'prompt_mode': 'default',
                '_game_assets_import': job['import_id']})
        job.update(state='preparing', project=project, templates=recipes, recipe_bindings=bindings,
                   profile=profile_to_dict(profile), error=None)
        self._save(job)
        self.pool.submit(self._run_import, job['import_id'], inspection)

    def upload(self, actor_id, values, uploads):
        return self.uploads.upload(actor_id, values, uploads)

    def _failed(self, job, error, *, native_worker=True):
        with self.lock:
            current = self._load(job['import_id'])
            if current['state'] not in ('cancelling', 'cancelled'):
                job['state'] = 'failed'
                if isinstance(error, (GameAssetError, ProjectError, EditError)):
                    job['error'] = {'code': error.code, 'message': str(error)[:2000]}
                else:
                    _LOG.error('native_operation_failed [%s] %s', job['import_id'], type(error).__name__)
                    job['error'] = {'code': 'unavailable', 'message': 'Native operation failed; inspect application diagnostics before retrying'}
                if job.get('kind') == 'export':
                    from .native_failure_details import capture_failure
                    details = capture_failure(self.runtime, error)
                    job['error'] = {'code': details['code'],
                                    'message': details['message'], 'details': details}
                self._save(job)
                # A browser can retry the instant it sees the failed revision.
                # Publish that revision and release our admission under one lock.
                # A library copy producer does not own the native worker slot.
                if native_worker:
                    self.running.discard(job['import_id'])
                return
        if native_worker:
            self._worker_finished(job['import_id'])

    def _pause_for_shutdown(self, job, error, state):
        if getattr(error, 'code', None) != 'cancelled' or not self.runtime.closing.is_set():
            return False
        with self.lock:
            if self._load(job['import_id'])['state'] in ('cancelling', 'cancelled'):
                return False
            job['state'] = state
            self._save(job)
        return True

    def _progress(self, job, guard=None):
        last = [0.0]
        if guard is None:
            guard = self._guard(job)
        def observe(value):
            guard()
            if self.runtime.closing.is_set():
                raise GameAssetError('cancelled', 'Application is stopping; the native import can be resumed')
            if monotonic() - last[0] >= 1.25 or value['phase'] in ('complete', 'publishing'):
                self.authorize(job['actor_id'], job['project']['id'])
                done = value.get('done', value.get('completed', 0))
                total = value.get('total', value.get('bytes', value.get('assets', value.get('sources', 0))))
                if value['phase'] == 'complete':
                    done = total
                job['progress'] = {'phase': value['phase'], 'done': done, 'total': total,
                                   **{key: value[key] for key in ('source_name', 'member_name') if key in value}}
                self._save(job)
                last[0] = monotonic()
        return observe

    def _run_import(self, identity, inspection=None):
        job = self._load(identity)
        directory = self._directory(identity)
        try:
            self._guard(job)()
            self.authorize(job['actor_id'], job['project']['id'])
            profile = self.runtime.game_assets.get_profile(job['intent']['profile_id'], job['intent']['profile_version'])
            if profile_to_dict(profile) != job['profile']:
                raise GameAssetError('version', 'Game profile changed before import; do not resume with a different profile')
            selected = job['intent']['sources']
            context = native_context(job['intent'])
            kinds = native_import_kinds(job['intent'])
            validate_profile_context(profile, self.runtime.game_assets, context, selected_sources=selected, import_kinds=list(kinds))
            capability = profile_capabilities(profile, self.runtime.game_assets,
                self.runtime.templates.registry, selected_sources=selected, import_kinds=list(kinds))
            if not capability['read']:
                raise GameAssetError(capability['reason'], 'Pinned native import codecs are unavailable')
            workspace = within(directory, 'workspace')
            snapshots = {}
            remaining = _document_budget()

            def remember(relative, digest, reference, document):
                # Store only serialized baseline data from this live import.
                # Never retain plugin state, native archives or a cross-job cache.
                nonlocal remaining
                if len(snapshots) >= 4096 or not remaining or len(document.raw) > remaining:
                    return
                stamp = self._recipe_key(reference, Path(relative).suffix.lower())
                recipe_name = job['recipe_bindings'][stamp]
                encoded = _document_snapshot(document, recipe_name).encode('utf-8')
                if len(encoded) <= remaining:
                    snapshots[(relative, digest, stamp, recipe_name)] = encoded
                    remaining -= len(encoded)

            preload = None
            if workspace.exists():
                result = load_workspace(workspace)
            else:
                with ExitStack() as stack:
                    streams = {name: stack.enter_context(within(directory, 'inputs', name).open('rb')) for name in selected}
                    guard = self._guard(job)
                    workers = native_graphic_capacity.image_workers()[0]
                    on_png = None
                    if (workers >= 3 and 'image' in kinds and not job.get('publication_started')
                            and job.get('inspection', {}).get('image', 0) >= native_blob_preload.MIN_IMAGES):
                        job['preloaded_graphics'] = True
                        self._save(job)
                        preload = native_blob_preload.Preload(self.runtime, job, guard)
                        on_png = stack.enter_context(preload.collecting())
                    result = create_workspace(streams, profile, workspace, self.runtime.game_assets,
                        self.runtime.templates.registry, context=context, selected_sources=selected, import_kinds=list(kinds),
                        progress=self._progress(job, guard),
                        cancel=guard, project_document_names=True, _inspection=inspection,
                        _workers=workers, _on_document=remember, _on_png=on_png,
                        _sealed_inputs=within(directory, 'inputs') if job.get('source_transport') == 'library' else None,
                        _cache_bytes=native_graphic_capacity.image_cache_budget() if 'image' in kinds else 0)
            if result.manifest['profile'] != job['profile']:
                raise GameAssetError('conflict', 'Native workspace profile conflicts with its import operation')
            if {source['name'] for source in result.manifest['sources']} != set(selected):
                raise GameAssetError('conflict', 'Native workspace source selection conflicts with its import operation')
            with self.runtime.project_work() as work:
                validate_import_binding(job, result, work.projects.get(job['project']['id']))
            # Keep the last SQLite handle from closing after every frame batch.
            # No shared transaction, connection or cached authorization.
            with keep_wal_open(self.runtime.paths.database):
                if preload is None:
                    self._publish_import(job, result, snapshots)
                else:
                    self._publish_import(job, result, snapshots, validated=preload.validated)
            native_blob_preload.reclaim(self.runtime, job)
            job.pop('preloaded_graphics', None)
            job['state'] = 'ready'
            job['progress'] = {'phase': 'complete', 'done': len(result.manifest['assets']), 'total': len(result.manifest['assets'])}
            self._save(job)
        except BaseException as error:
            try:
                native_blob_preload.reclaim(self.runtime, job)
            except Exception:
                _LOG.exception('native_blob_cleanup_failed operation=%s', identity)
            if not self._pause_for_shutdown(job, error, 'preparing'):
                # This worker already releases its own slot in finally.
                self._failed(job, error, native_worker=False)
        finally:
            self._worker_finished(identity)

    def _publish_import(self, job, result, snapshots, *, validated=None):
        actor_id, project_id = job['actor_id'], job['project']['id']
        # Reopen the durable manifest immediately before publication; never
        # adopt another language binding after a resumed workspace replacement.
        current = load_workspace(result.root)
        if current.manifest != result.manifest:
            raise GameAssetError('lineage', 'Native workspace changed before publication')
        with self.runtime.project_work() as work:
            validate_import_binding(job, current, work.projects.get(project_id))
        root = within(self.runtime.paths.projects, job['project']['folder'])
        documents, images = {}, {}
        assets = result.manifest['assets']
        guard = self._guard(job)
        frames = [(item, frame) for item in assets if item['kind'] == 'image' for frame in item['frames']]
        actor = Actor(actor_id)
        resumed = job.get('publication_started', False)
        sizes = {}
        if frames:
            with self.runtime.project_graphics.work() as work:
                self.runtime.project_graphics.authorize_in_work(work, actor, project_id, 'edit')
                sizes = native_graphic_capacity.preflight(work, self.runtime.project_graphics, actor, project_id,
                    job, result.root, frames, guard, database=self.runtime.paths.database)
        with self.lock:
            guard()
            # Cancellation and this durable boundary are mutually exclusive.
            # Publication contains ordinary incremental document/graphic
            # commits, so it must finish or use existing failure recovery.
            current = self._load(job['import_id'])
            if current['state'] in ('cancelling', 'cancelled'):
                raise GameAssetError('cancelled', 'Native import was cancelled')
            job['publication_started'] = True
            job['progress'] = {'phase': 'publishing', 'done': 0, 'total': len(frames)}
            self._save(job)
        for item in assets:
            if item['kind'] != 'dialogue':
                continue
            relative = item['document_path']
            guard()
            source, destination = within(result.root, relative), within(root, relative)
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                if _hash(source) != item['native_sha256']:
                    raise GameAssetError('conflict', 'Native source document changed before publication')
                if _hash(destination) != item['native_sha256']:
                    raise GameAssetError('conflict', 'Imported scenario differs from its immutable native source')
            else:
                from uuid import uuid4
                temporary = destination.with_name(destination.name + '.' + uuid4().hex + '.pending')
                try:
                    digest = sha256()
                    with source.open('rb') as original, temporary.open('xb') as output:
                        while chunk := original.read(_CHUNK):
                            digest.update(chunk)
                            output.write(chunk)
                    if digest.hexdigest() != item['native_sha256']:
                        raise GameAssetError('conflict', 'Native source document changed before publication')
                    os.replace(temporary, destination)
                finally:
                    temporary.unlink(missing_ok=True)
            from scriptneko.game_assets.contracts import CodecRef
            from scriptneko.adapters.document_transfers import recipe_digest
            from scriptneko.adapters.persistence.projects import DocumentsRepository
            reference = CodecRef(**item['codec'])
            stamp = self._recipe_key(reference, Path(relative).suffix.lower())
            recipe_name = job['recipe_bindings'][stamp]
            recipe = self.runtime.templates.get_template(recipe_name)
            if recipe is None or recipe.template_type != reference.codec_id or recipe.config != configuration(reference.config):
                raise GameAssetError('conflict', 'Published native recipe changed before document assignment')
            _format_pin(self.runtime.templates.registry, reference)
            # The manifest, file hash, current recipe and codec pin above
            # remain mandatory even on a hit. Resumed jobs start empty.
            encoded = snapshots.pop((relative, item['native_sha256'], stamp, recipe_name), None)
            if encoded is None:
                with source.open('rb') as stream:
                    raw = stream.read(min(item['native_size'], 64 * 1024**2) + 1)
                if len(raw) != item['native_size'] or sha256(raw).hexdigest() != item['native_sha256']:
                    raise GameAssetError('conflict', 'Native source document changed before parsing')
                document = self.runtime.templates.registry.parse(reference.codec_id, raw, configuration(reference.config))
                del raw
                snapshot = _document_snapshot(document, recipe_name)
                del document
            else:
                snapshot = encoded.decode('utf-8')
                del encoded
            with self.runtime.project_work(write=True) as work:
                ProjectsService._project(work.projects, actor_id, project_id, admin=True)
                document_id = DocumentsRepository(work.connection).ensure(project_id, relative)
                baseline = work.connection.execute('SELECT recipe_hash,snapshot FROM document_baselines WHERE document_id=?', (document_id,)).fetchone()
                if baseline is not None and (baseline['recipe_hash'] != recipe_digest(recipe.recipe)
                                            or json.loads(baseline['snapshot']).get('recipe_name') != recipe_name):
                    raise GameAssetError('conflict', 'Native document has a different assigned recipe')
                if baseline is None:
                    work.connection.execute('''INSERT INTO document_baselines(document_id,source_hash,output_hash,recipe_hash,snapshot)
                        VALUES(?,?,?,?,?)''', (document_id, item['native_sha256'], None, recipe_digest(recipe.recipe), snapshot))
                work.commit()
            documents[relative] = relative
            del snapshot
        if validated is None:
            validated = {}
        def prepare_frame(image_path, filename, digest, size):
            # Queue admission uses preflight sizes. Recheck containment at the
            # actual read on a worker and never rely on a previously resolved path.
            try:
                with reader.open(image_path) as stream:
                    if os.fstat(stream.fileno()).st_size != size:
                        raise GameAssetError('conflict', 'Native editable image changed before publication')
                    content = self.runtime.project_graphics.images.prepare(
                        stream, filename, warm_thumbnail=False, _validated=validated, _expected_size=size)
            except GameLibraryPathError as error:
                raise GameAssetError('conflict', 'Native editable image changed before publication') from error
            if content['sha256'] != digest or content['size'] != size:
                raise GameAssetError('conflict', 'Native editable image changed before publication')
            return content

        workers = native_graphic_capacity.image_workers()[1]
        batch_limit = native_graphic_capacity.PUBLISH_BATCH_BYTES
        # For long imports amortize commits across more small PNGs. Keep
        # the same byte ceiling and smaller recovery and low-memory batches.
        batch_count = 96 if workers > 2 and not resumed and len(frames) >= 512 else 32
        queue_limit = batch_limit * (2 if workers > 2 and not resumed else 1)
        # The root lease outlives every submitted file read. Only the writer
        # thread borrows the SQLite connection, one fresh transaction per batch.
        with (
            (read_scope(result.root) if frames else nullcontext()) as reader,
            native_graphics_writer(self.runtime.project_graphics.work) as writer,
            ThreadPoolExecutor(max_workers=workers, thread_name_prefix='native-png') as pool,
        ):
            position = queued_bytes = 0
            next_progress = 0.0
            queue = deque()
            while position < len(frames):
                guard()
                self.authorize(actor_id, project_id)
                # Keep up to one more batch decoding during the writer commit.
                # Prefetch can use a second buffer, never a larger transaction.
                # Only a resumed job can have committed receipts before this loop.
                # Every write still checks authorization and the exact operation.
                start = position + len(queue)
                limit = min(len(frames), position + batch_count * (1 if resumed else 2))
                with (self.runtime.project_graphics.work() if resumed else nullcontext()) as work:
                    for idx in range(start, limit):
                        item, frame = frames[idx]
                        image_path, filename, values = native_graphic_capacity.request(job, item, frame)
                        if resumed:
                            receipt = self.runtime.project_graphics.import_asset_receipt_in_work(
                                work, actor, project_id, values, filename=filename, source_digest=frame['png_sha256'])
                            if receipt is not None:
                                images[image_path] = {'graphic_id': receipt['graphic']['id'], 'source_version_id': receipt['version']['id']}
                                queue.append(None)
                                continue
                        size = sizes.get(image_path)
                        if size is None:
                            raise GameAssetError('conflict', 'Native graphic receipt changed during publication')
                        if queue and queued_bytes + size > queue_limit:
                            break
                        guard()
                        future = pool.submit(prepare_frame, image_path, filename, frame['png_sha256'], size)
                        queue.append((image_path, values, size, future))
                        queued_bytes += size
                prepared, batch_bytes = [], 0
                for _ in range(min(batch_count, len(queue))):
                    if prepared and queue[0] is not None and batch_bytes + queue[0][2] > batch_limit:
                        break
                    entry = queue.popleft()
                    position += 1
                    if entry is not None:
                        image_path, values, size, future = entry
                        prepared.append((image_path, values, future.result()))
                        batch_bytes += size
                        guard()
                if prepared:
                    with writer(write=True) as work:
                        native_graphic_capacity.require_disk(self.runtime.paths.database, batch_bytes, len(prepared), batch=True)
                        with self.runtime.project_graphics.native_import_batch(work, actor, project_id):
                            for image_path, values, content in prepared:
                                published = self.runtime.project_graphics.import_asset_prepared_in_work(work, actor, project_id, values, content)
                                images[image_path] = {'graphic_id': published['graphic']['id'], 'source_version_id': published['version']['id']}
                        work.commit()
                    queued_bytes -= batch_bytes
                    prepared.clear()
                    del content, future, entry
                # Receipts, not progress counters, determine recovery. Throttle
                # only intermediate metadata fsyncs, never the publication boundary.
                if position == len(frames) or monotonic() >= next_progress:
                    job['progress'] = {'phase': 'publishing', 'done': position, 'total': len(frames)}
                    self._save(job)
                    next_progress = monotonic() + 1.25
        _atomic(within(self._directory(job['import_id']), 'publication.json'), {'documents': documents, 'images': images})
        job['files'] = sorted(item['document_path'] for item in assets
                              if item['kind'] == 'dialogue' and item['units'] > 0)
        self.authorize(actor_id, project_id)

    def graphics_only_ready(self, actor_id, project_id):
        """Trusted empty-recipe exception: actual completed native image scope."""
        self.authorize(actor_id, project_id)
        with self.runtime.project_work() as work:
            project = work.projects.get(project_id)
        identity = project.metadata.get('_game_assets_import')
        if not identity:
            return False
        try:
            job = self._load(identity)
            if (job['kind'] != 'import' or job['state'] != 'ready' or job.get('project', {}).get('id') != project_id
                    or job.get('inspection', {}).get('dialogue') != 0 or not job.get('inspection', {}).get('image')):
                return False
            result = load_workspace(within(self._directory(identity), 'workspace'))
            validate_import_binding(job, result, project)
            if not result.manifest['assets'] or any(a['kind'] != 'image' for a in result.manifest['assets']):
                return False
            publication = json.loads(within(self._directory(identity), 'publication.json').read_text(encoding='utf-8'))
            expected = {f['image_path'] for a in result.manifest['assets'] for f in a['frames']}
            return set(publication.get('images', {})) == expected and not publication.get('documents')
        except (GameAssetError, OSError, ValueError, KeyError, TypeError):
            return False

    def editor_hidden_files(self, project):
        """Exclude only original native scenarios with no translatable units.

        The caller has already authorized this project for editor access. This
        read executes no plugin, writes nothing and does not require an admin:
        project collaborators must see the same document inventory.
        """
        identity = project.metadata.get('_game_assets_import')
        if not identity:
            return frozenset()
        try:
            job = self._load(identity)
            if (job['kind'] != 'import' or job['state'] != 'ready'
                    or not isinstance(job.get('project'), dict)
                    or job['project'].get('id') != project.id
                    or job['project'].get('folder') != project.folder):
                raise GameAssetError('workspace', 'Native publication does not match this project')
            result = load_workspace(within(self._directory(identity), 'workspace'))
            validate_import_binding(job, result, project)
            expected = {asset['document_path']: asset['document_path']
                        for asset in result.manifest['assets'] if asset['kind'] == 'dialogue'}
            path = within(self._directory(identity), 'publication.json')
            if path.stat().st_size > 64 * 1024**2:
                raise GameAssetError('limit', 'Native publication metadata exceeds limit')
            publication = json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(publication, dict) or publication.get('documents') != expected:
                raise GameAssetError('workspace', 'Native document publication is incomplete')
            return frozenset(asset['document_path'] for asset in result.manifest['assets']
                             if asset['kind'] == 'dialogue' and asset['units'] == 0)
        except (GameAssetError, OSError, ValueError, KeyError, TypeError) as error:
            raise EditError('unavailable', 'Native project source inventory is unavailable') from error

    def status(self, actor_id, identity):
        with self.lock:
            # _owned reads a private job dictionary. Capture restart/admission
            # decisions with that revision, then release the progress lock
            # before checking every source's filesystem receipt in _public.
            job = self._owned(actor_id, identity)
            if job['kind'] == 'import':
                job = self._settle_cancel(job)
                if job.get('source_transport') == 'library' and hasattr(self.runtime, 'game_library'):
                    self.runtime.game_library.recover(job)
                interrupted_receiving = job['state'] == 'receiving' or (job['state'] == 'failed' and job.get('error', {}).get('code') == 'cancelled' and not job.get('project'))
                if (interrupted_receiving and 'upload' in job and identity not in self.running
                        and not self.runtime.closing.is_set() and self.uploads.can_resume_seal(job)):
                    if job['state'] == 'failed':
                        # A recovered shutdown is active work again, not a
                        # terminal failure that would hide its stop action.
                        job.update(state='receiving', error=None)
                        self._save(job)
                    self.running.add(identity)
                    self.pool.submit(self.uploads._seal_job, identity)
                if (job['state'] == 'preparing' and identity not in self.running
                        and not self.runtime.closing.is_set()):
                    self.running.add(identity)
                    self.pool.submit(self._run_import, identity)
                active = identity in self.running
        if job['kind'] == 'export':
            return self.runtime.game_asset_exports.status(actor_id, identity)
        self._cleanup_cancelled(job)
        if job['state'] == 'cancelled':
            job = self._owned(actor_id, identity)
        value = self._public(job, active=active)
        self.authorize(actor_id, job['project']['id'] if job.get('project') else None)
        return value

    def events(self, actor_id, identity):
        revision = -1
        while True:
            if self.runtime.closing.is_set():
                return
            try:
                value = self.status(actor_id, identity)
                if value['revision'] != revision:
                    revision = value['revision']
                    yield 'event: progress\ndata: ' + json.dumps(value, ensure_ascii=False) + '\n\n'
                if value['state'] in ('ready', 'failed', 'cancelled'):
                    return
                with self.changed:
                    # A worker may have saved/notified while the unlocked
                    # filesystem projection or the previous yield was running.
                    if self._load(identity)['revision'] != revision:
                        continue
                    self.changed.wait(timeout=15)
            except (GameAssetError, ProjectError) as error:
                if error.code not in ('unauthenticated', 'forbidden', 'not_found'):
                    raise
                yield 'event: revoked\ndata: ' + json.dumps({'code': error.code}) + '\n\n'
                return
            yield ': heartbeat\n\n'

    def project_status(self, actor_id, project_id):
        self.authorize(actor_id, project_id)
        with self.runtime.project_work() as work:
            project = work.projects.get(project_id)
            identity = project.metadata.get('_game_assets_import')
        if not identity:
            return {'success': True, 'available': False}
        job = self._load(identity)
        return {'success': True, 'available': job['state'] == 'ready', **self._public(job)}

