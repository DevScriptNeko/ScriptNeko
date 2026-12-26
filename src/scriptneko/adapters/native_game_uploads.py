"""Bounded resumable native intake, independent of HTTP body parsers.

Every part has immutable size/hash evidence. Assembly owns only this operation's
generated staging; it never replaces an existing archive with different bytes.
The HTTP host keeps its ordinary body cap and sends at most 8 MiB per request.
"""
from hashlib import sha256
import io
import os
import re
import shutil
from threading import RLock
from time import monotonic, time
from uuid import uuid4

from scriptneko.game_assets.contracts import GameAssetError, MAX_GAME_SOURCES, profile_to_dict
from scriptneko.game_assets.workspace import profile_capabilities, validate_profile_context
from scriptneko.game_assets.packages import profile_files
from scriptneko.game_assets.import_scope import ALL_IMPORT_KINDS, validate_import_kinds, native_import_kinds
from scriptneko.paths import components, within
from scriptneko.languages import LanguagePair
from scriptneko.services.projects import validate_metadata
from .native_game_binding import native_context

PART_SIZE = 8 * 1024**2
MAX_UPLOAD_BYTES = 16 * 1024**3
_RESERVE = 128 * 1024**2
_HASH = re.compile(r'[a-f0-9]{64}\Z')
_CHUNK = 1024 * 1024


def _file_hash(path, guard, maximum):
    digest = sha256()
    total = 0
    with path.open('rb') as stream:
        while chunk := stream.read(min(_CHUNK, maximum + 1 - total)):
            guard()
            total += len(chunk)
            if total > maximum:
                raise GameAssetError('upload_changed', 'Native bytes exceed their frozen size')
            digest.update(chunk)
    return digest.hexdigest()


class _LibraryBatch:
    """One private copy worker owns a sequential stream per library source.

    Legacy jobs use separate parts. For a fresh stream, fsync the contiguous
    file before each journal checkpoint. Replay verifies the existing prefix,
    including any bytes written after the last durable checkpoint.
    """
    def __init__(self, owner, job, guard):
        self.owner, self.job, self.guard = owner, job, guard
        self.sources = {s['name']: s for s in job['upload']['sources']}
        self.received = sum(part['size'] for s in self.sources.values() for part in s['parts'].values())
        self.total = sum(s['size'] for s in self.sources.values())
        self.pending = 0
        self.deadline = monotonic() + 0.25
        self.stage = self.stream = None
        self.dirty = False

    def _sync(self):
        if self.dirty:
            self.stream.flush()
            os.fsync(self.stream.fileno())
            self.dirty = False

    def close(self):
        try:
            self.flush()
        finally:
            if self.stream is not None:
                self.stream.close()

    def write(self, source, position, data, receipt):
        if position == 0:
            path = within(self.stage, source['name'])
            path.parent.mkdir(parents=True, exist_ok=True)
            self.stream = path.open('r+b' if path.exists() else 'xb')
            info = os.fstat(self.stream.fileno())
            if info.st_nlink != 1 or info.st_size > source['size']:
                raise GameAssetError('upload_changed', 'Invalid private library staging file')
            self.existing = info.st_size
        if self.stream.tell() != position:
            raise GameAssetError('conflict', 'Expected sequential local source bytes')
        previous = source['parts'].get(str(position))
        if previous is not None and previous != receipt:
            raise GameAssetError('conflict', 'Native part offset already belongs to different bytes')
        # A stopped process may leave an uncommitted partial tail. Only
        # append after matching its complete prefix against the live source.
        prefix = max(0, min(len(data), self.existing - position))
        if prefix and self.stream.read(prefix) != data[:prefix]:
            raise GameAssetError('upload_changed', 'Private library source bytes changed')
        if prefix and previous is None:
            # An orphan may have reached the OS cache but not stable storage.
            self.dirty = True
        if prefix < len(data):
            if shutil.disk_usage(self.owner.root).free < len(data) - prefix + _RESERVE:
                raise GameAssetError('disk_space', 'Not enough free disk space for the native part')
            self.stream.write(memoryview(data)[prefix:])
            self.dirty = True
        if position + len(data) == source['size']:
            self._sync()
            self.stream.close()
            self.stream = None
        source['parts'][str(position)] = receipt
        self.record(0 if previous else len(data))

    def record(self, size):
        self.received += size
        self.pending += 1
        self.job['progress'] = {'phase': 'upload', 'done': self.received, 'total': self.total}
        if self.pending >= 16 or monotonic() >= self.deadline:
            self.flush()

    def flush(self):
        if self.pending:
            self._sync()
            # _save serializes with stop requests and honors cancellation.
            self.owner._save(self.job)
            self.pending = 0
            self.deadline = monotonic() + 0.25


class NativeGameUploads:
    def __init__(self, owner):
        self.owner = owner
        # A replacement discovery adapter can see an existing receiving job
        # while the original adapter is still writing its private stream.
        self.library_lock = RLock()
        self.library_copying = set()

    @staticmethod
    def _acknowledged(job, source, position):
        """A part command acknowledges only its committed immutable evidence.

        Full availability is read at begin/status/seal. Rebuilding every source's
        filesystem receipt on each PUT makes loose-file intake quadratic.
        """
        return {'success': True, 'import_id': job['import_id'], 'kind': 'import',
                'state': job['state'], 'revision': job['revision'],
                'part': {'source_name': source['name'], 'position': position, **source['parts'][str(position)]}}

    @staticmethod
    def _files(value):
        if type(value) is not list or not 1 <= len(value) <= MAX_GAME_SOURCES:
            raise GameAssetError('sources', f'Declare one to {MAX_GAME_SOURCES} native source files')
        result, names = [], set()
        for item in value:
            if (type(item) is not dict or set(item) != {'name', 'size'} or type(item['name']) is not str
                    or type(item['size']) is not int or not 0 < item['size'] <= MAX_UPLOAD_BYTES):
                raise GameAssetError('sources', 'Native file declarations require a name and positive byte size')
            try:
                if '/'.join(components(item['name'])) != item['name'] or len(item['name'].encode('utf-8')) > 1024:
                    raise ValueError()
            except (ValueError, UnicodeError):
                raise GameAssetError('sources', 'Native source names must be canonical relative paths') from None
            if item['name'] in names:
                raise GameAssetError('sources', 'Native source names must be unique')
            names.add(item['name'])
            result.append(dict(item))
        if sum(item['size'] for item in result) > MAX_UPLOAD_BYTES:
            raise GameAssetError('limit', 'Native uploads exceed the 16 GiB size limit')
        return sorted(result, key=lambda item: item['name'])

    def _metadata(self, actor_id, values):
        self.owner.authorize(actor_id)
        fields = {'name', 'folder', 'profile_id', 'profile_version', 'operation_id', 'files',
                  'source_locale', 'target_locale'}
        if (type(values) is not dict or set(values) - {'import_kinds', 'videos'} != fields
                or ('videos' in values and type(values['videos']) is not bool)
                or any(type(values[key]) is not str for key in fields - {'files'})):
            raise GameAssetError('invalid', 'Supply exactly native project metadata and file declarations')
        kinds = validate_import_kinds(values.get('import_kinds', list(ALL_IMPORT_KINDS)))
        directory = self.owner._directory(values['operation_id'])
        validate_metadata({'name': values['name'], 'folder': values['folder'], 'templates': [],
                           'status': 'draft', 'engine': '', 'source_locale': values['source_locale'],
                           'target_locale': values['target_locale'], 'prompt_mode': 'default'})
        pair = LanguagePair(values['source_locale'], values['target_locale'])
        if (pair.source, pair.target) != (values['source_locale'], values['target_locale']):
            raise GameAssetError('invalid', 'Native project languages must use canonical language tags')
        try:
            within(self.owner.runtime.paths.projects, values['folder'])
        except (ValueError, UnicodeError):
            raise GameAssetError('invalid', 'Project folder must be a portable relative path') from None
        files = self._files(values['files'])
        intent = {key: values[key] for key in ('name', 'folder', 'profile_id', 'profile_version',
                                              'source_locale', 'target_locale')}
        intent.update(sources=[item['name'] for item in files], files=files, import_kinds=list(kinds))
        # Visibility of read-only video references is independent of the two
        # editable SDK kinds. Keep omitted choices absent for old replays.
        if 'videos' in values:
            intent['videos'] = values['videos']
        return directory, intent

    @staticmethod
    def _state(job):
        upload = job.get('upload')
        if (type(upload) is not dict or set(upload) != {'part_size', 'sealed', 'sources'}
                or type(upload['part_size']) is not int or upload['part_size'] != PART_SIZE
                or type(upload['sealed']) is not bool or type(upload['sources']) is not list
                or len(upload['sources']) != len(job['intent']['files'])):
            raise GameAssetError('lineage', 'Native upload state is invalid')
        for source, declared in zip(upload['sources'], job['intent']['files']):
            if (type(source) is not dict or set(source) != {'name', 'size', 'parts'}
                    or source['name'] != declared['name'] or source['size'] != declared['size']
                    or type(source['parts']) is not dict):
                raise GameAssetError('lineage', 'Native upload source evidence is invalid')
            for key, part in source['parts'].items():
                if type(key) is not str or not re.fullmatch(r'0|[1-9][0-9]{0,10}', key):
                    raise GameAssetError('lineage', 'Native upload part position is invalid')
                position = int(key)
                if (position >= source['size'] or position % PART_SIZE
                        or type(part) is not dict or set(part) != {'size', 'sha256'}
                        or type(part['size']) is not int or part['size'] != min(PART_SIZE, source['size'] - position)
                        or type(part['sha256']) is not str or not _HASH.fullmatch(part['sha256'])):
                    raise GameAssetError('lineage', 'Native upload part evidence is invalid')
        return upload

    def _part_path(self, job, source, position):
        identity = sha256(source['name'].encode('utf-8')).hexdigest()
        return within(self.owner._directory(job['import_id']), 'parts', identity, f'{position:016x}.bin')

    def public(self, job):
        return self._receipt(job, live_local=False)

    def local_progress(self, job):
        # A library import never asks the browser to supply missing parts.
        # Report durable acknowledgements for this live revision only. Recovery,
        # replay, sealing and status outside active work still inspect real files.
        return self._receipt(job, live_local=True)

    def _receipt(self, job, *, live_local):
        upload = self._state(job)
        sources = []
        directory = None if live_local else self.owner._directory(job['import_id'])
        for source in upload['sources']:
            assembled = False
            if directory is not None and source['parts']:
                path = within(directory, 'inputs', source['name'])
                assembled = path.is_file() and path.stat().st_size == source['size']
            staged_size = 0
            if directory is not None and not assembled and source['parts'] and job.get('source_transport') == 'library':
                staged = within(directory, 'parts', 'library', source['name'])
                if staged.is_file():
                    staged_size = staged.stat().st_size
            parts = []
            for key, part in source['parts'].items():
                position = int(key)
                if not live_local and not assembled and position + part['size'] > staged_size:
                    path = self._part_path(job, source, position)
                    if not path.is_file() or path.stat().st_size != part['size']:
                        continue
                parts.append(dict(position=position, **part))
            parts.sort(key=lambda part: part['position'])
            sources.append({'name': source['name'], 'size': source['size'], 'parts': parts,
                            'received_bytes': sum(part['size'] for part in parts)})
        return {'part_size': PART_SIZE, 'sealed': upload['sealed'], 'sources': sources,
                'total_bytes': sum(source['size'] for source in sources),
                'received_bytes': sum(source['received_bytes'] for source in sources)}

    def begin(self, actor_id, values, *, local_source=None, local_profile=None):
        from .vn_intake import import_profile
        directory, intent = self._metadata(actor_id, values)
        profile = import_profile(self.owner.runtime, intent, local=local_source is not None, snapshot=local_profile)
        # Pure, before disk admission, job allocation, upload or source I/O.
        validate_profile_context(profile, self.owner.runtime.game_assets, native_context(intent),
                                 selected_sources=intent['sources'], import_kinds=list(native_import_kinds(intent)))
        with self.owner.lock:
            if directory.exists():
                job = self.owner._owned(actor_id, values['operation_id'])
                if job['state'] in ('cancelling', 'cancelled'):
                    raise GameAssetError('cancelled', 'Native import was cancelled; start a new operation')
                transport = 'library' if local_source is not None else 'browser'
                if job.get('source_transport', 'browser') != transport:
                    raise GameAssetError('conflict', 'Native source transport is frozen')
                if local_source is not None and job.get('local_source') != local_source:
                    raise GameAssetError('conflict', 'Local installation source evidence is frozen')
                if job['kind'] != 'import' or job.get('intent') != intent:
                    raise GameAssetError('conflict', 'Operation ID belongs to different native input declarations')
                self._state(job)
                if job['state'] not in ('preparing', 'ready'):
                    profile = import_profile(self.owner.runtime, intent, local=local_source is not None, snapshot=local_profile)
                    if profile_to_dict(profile) != job['profile']:
                        raise GameAssetError('version', 'Pinned game profile changed before native upload resume')
                if job['state'] == 'failed' and not job.get('project'):
                    # An explicit begin retry reopens receiving. A status read
                    # never discards a previously accepted seal command.
                    job['upload']['sealed'] = False
                    job.update(state='receiving', error=None)
                    received = self.public(job)
                    job['progress'] = {'phase': 'upload', 'done': received['received_bytes'], 'total': received['total_bytes']}
                    self.owner._save(job)
                return self.owner._public(job)
        # Do not receive a potentially multi-gigabyte archive for a project
        # that cannot be created safely. Existing operations above still resume.
        storage = self.owner.runtime.projects.creation_storage
        if storage is not None:
            storage.validate_filesystem()
        if set(intent['sources']) - {source.name for source in profile_files(profile)}:
            raise GameAssetError('sources', 'Select only files declared by the pinned game profile')
        capability = profile_capabilities(profile, self.owner.runtime.game_assets,
                                         self.owner.runtime.templates.registry, selected_sources=intent['sources'],
                                         import_kinds=intent['import_kinds'])
        if not capability['read']:
            raise GameAssetError(capability['reason'], 'The game profile requires unavailable pinned codecs')
        total = sum(item['size'] for item in intent['files'])
        if shutil.disk_usage(self.owner.root).free < 2 * total + _RESERVE:
            raise GameAssetError('disk_space', 'Not enough free disk space for native parts and archive assembly')
        with self.owner.lock:
            if directory.exists():
                raise GameAssetError('conflict', 'Native operation was created concurrently; inspect its status')
            job = {'import_id': values['operation_id'], 'actor_id': actor_id, 'kind': 'import', 'intent': intent,
                   'profile': profile_to_dict(profile), 'state': 'receiving', 'created_at': time(),
                   'files': [], 'templates': [], 'project': None, 'input_fingerprints': {}, 'error': None,
                   'progress': {'phase': 'upload', 'done': 0, 'total': total},
                   'upload': {'part_size': PART_SIZE, 'sealed': False,
                              'sources': [item | {'parts': {}} for item in intent['files']]}}
            if local_source is not None:
                from .game_library import GameLibrary
                job.update(source_transport='library', local_source=local_source)
                GameLibrary.validate_source(job)
            directory.mkdir()
            self.owner._save(job)
            return self.owner._public(job)

    def library_batch(self, job, guard, *, sequential=False):
        if job.get('source_transport') != 'library' or job['state'] != 'receiving' or self.can_resume_seal(job):
            raise GameAssetError('conflict', 'Expected a local receiving operation')
        batch = _LibraryBatch(self.owner, job, guard)
        if sequential:
            directory = self.owner._directory(job['import_id'])
            parts = within(directory, 'parts')
            stage = within(directory, 'parts', 'library')
            if stage.is_dir() or (not parts.exists() and not batch.received and not within(directory, 'inputs').exists()):
                stage.mkdir(parents=True, exist_ok=True)
                batch.stage = stage
        return batch

    def _source(self, job, source_name, position, expected_sha256, batch=None):
        if type(source_name) is not str or type(position) is not int:
            raise GameAssetError('invalid', 'A declared source and integer byte offset are required')
        source = (batch.sources.get(source_name) if batch is not None else
                  next((source for source in self._state(job)['sources'] if source['name'] == source_name), None))
        if source is None:
            raise GameAssetError('sources', 'Native source is absent from the frozen declarations')
        if position < 0 or position >= source['size'] or position % PART_SIZE:
            raise GameAssetError('invalid', 'Native part offset must align to the 8 MiB boundary')
        if batch is None and (type(expected_sha256) is not str or not _HASH.fullmatch(expected_sha256)):
            raise GameAssetError('invalid', 'Native part requires a lowercase SHA-256 digest')
        return source

    def _verify_previous(self, job, source, position, previous, guard):
        path = self._part_path(job, source, position)
        if path.exists():
            if not path.is_file() or path.stat().st_size != previous['size'] or _file_hash(path, guard, previous['size']) != previous['sha256']:
                raise GameAssetError('upload_changed', 'A committed native part was modified')
            return True
        path = within(self.owner._directory(job['import_id']), 'inputs', source['name'])
        if path.is_file() and path.stat().st_size == source['size']:
            with path.open('rb') as stream:
                guard()
                stream.seek(position)
                raw = stream.read(previous['size'])
            if sha256(raw).hexdigest() != previous['sha256']:
                raise GameAssetError('upload_changed', 'A committed native archive part was modified')
            return True
        return False

    def part(self, actor_id, identity, source_name, position, data, expected_sha256, *, local=False, batch=None):
        with self.owner.lock:
            if batch is not None:
                job = batch.job
                if (not local or batch.owner is not self.owner or job['actor_id'] != actor_id
                        or job['import_id'] != identity or expected_sha256 is not None):
                    raise GameAssetError('conflict', 'Invalid local batch owner')
                batch.guard()
            else:
                job = self.owner._owned(actor_id, identity)
            if (job.get('source_transport') == 'library') != local:
                raise GameAssetError('conflict', 'Native source transport is frozen')
            if job['kind'] != 'import':
                raise GameAssetError('not_found', 'Native import not found')
            if job['state'] in ('cancelling', 'cancelled'):
                raise GameAssetError('cancelled', 'Native import was cancelled')
            source = self._source(job, source_name, position, expected_sha256, batch)
            expected_size = min(PART_SIZE, source['size'] - position)
            if type(data) is not bytes or len(data) != expected_size:
                raise GameAssetError('limit', 'Native part must have exactly the declared bounded byte length')
            actual = sha256(data).hexdigest()
            if batch is not None:
                expected_sha256 = actual
            if actual != expected_sha256:
                raise GameAssetError('part_digest', 'Native part does not match its SHA-256 digest')
            if batch is not None and batch.stage is not None:
                if identity in self.owner.running or job['state'] != 'receiving':
                    raise GameAssetError('conflict', 'Local copy is no longer receiving')
                return batch.write(source, position, data, {'size': len(data), 'sha256': actual})
            previous = source['parts'].get(str(position))
            guard = batch.guard if batch is not None else self.owner._guard(job)
            if previous:
                if previous != {'size': len(data), 'sha256': expected_sha256}:
                    raise GameAssetError('conflict', 'Native part offset already belongs to different bytes')
                if self._verify_previous(job, source, position, previous, guard):
                    return self._acknowledged(job, source, position)
            if identity in self.owner.running or job['state'] in ('preparing', 'ready', 'cancelled'):
                raise GameAssetError('conflict', 'Native operation cannot receive new parts in its current state')
            path = self._part_path(job, source, position)
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists():
                # A rename can precede its JSON receipt in a terminated process.
                if path.stat().st_size != len(data) or _file_hash(path, guard, len(data)) != expected_sha256:
                    raise GameAssetError('conflict', 'Uncommitted native part has different bytes')
            else:
                if shutil.disk_usage(self.owner.root).free < len(data) + _RESERVE:
                    raise GameAssetError('disk_space', 'Not enough free disk space for the native part')
                temporary = within(path.parent, '.pending-' + uuid4().hex)
                self._remove_pending_parts(path.parent)
                try:
                    with temporary.open('xb') as stream:
                        guard()
                        stream.write(data)
                        stream.flush()
                        os.fsync(stream.fileno())
                    guard()
                    os.rename(temporary, path)
                finally:
                    if temporary.exists():
                        temporary.unlink()
            source['parts'][str(position)] = {'size': len(data), 'sha256': expected_sha256}
            job['upload']['sealed'] = False
            if batch is not None:
                batch.record(0 if previous else len(data))
                return
            job.update(state='receiving', error=None,
                       progress={'phase': 'upload', 'done': sum(part['size'] for item in job['upload']['sources'] for part in item['parts'].values()),
                                 'total': sum(item['size'] for item in job['upload']['sources'])})
            self.owner._save(job)
            return self._acknowledged(job, source, position)

    @staticmethod
    def _remove_pending_parts(parent):
        if not parent.is_dir():
            return
        for candidate in parent.glob('.pending-*'):
            if re.fullmatch(r'\.pending-[a-f0-9]{32}', candidate.name):
                owned = within(parent, candidate.name)
                if owned.is_file():
                    owned.unlink()

    def seal(self, actor_id, identity, *, local=False):
        with self.owner.lock:
            job = self.owner._owned(actor_id, identity)
            if (job.get('source_transport') == 'library') != local:
                raise GameAssetError('conflict', 'Native source transport is frozen')
            if job['kind'] != 'import':
                raise GameAssetError('not_found', 'Native import not found')
            if job['state'] in ('cancelling', 'cancelled'):
                raise GameAssetError('cancelled', 'Native import was cancelled')
            upload = self._state(job)
            if identity in self.owner.running or job['state'] in ('preparing', 'ready'):
                return self.owner._public(job)
            for source in upload['sources']:
                if set(source['parts']) != {str(position) for position in range(0, source['size'], PART_SIZE)}:
                    raise GameAssetError('upload_incomplete', 'Receive every declared native part before sealing')
            if self.owner.runtime.closing.is_set():
                raise GameAssetError('cancelled', 'Application is stopping; resume this native upload after restart')
            if len(self.owner.running) >= 2:
                raise GameAssetError('limit', 'Two native operations are active; wait for completion')
            # Sealed means the explicit command was durably accepted, not that
            # assembly already finished. Persist it before queue submission.
            upload['sealed'] = True
            job.update(state='receiving', error=None, progress={'phase': 'seal', 'done': 0,
                       'total': sum(source['size'] for source in upload['sources'])})
            self.owner._save(job)
            self.owner.running.add(identity)
            try:
                self.owner.pool.submit(self._seal_job, identity)
            except BaseException as error:
                self.owner._failed(job, error)
                raise
            return self.owner._public(job)

    def _clean_stages(self, directory):
        for candidate in directory.glob('assembling-*'):
            if re.fullmatch(r'assembling-[a-f0-9]{32}', candidate.name):
                target = within(directory, candidate.name)
                if target.resolve().parent != directory.resolve() or not target.is_dir():
                    raise GameAssetError('conflict', 'Native assembly staging is invalid')
                shutil.rmtree(target)

    def _remove_parts(self, job):
        directory = self.owner._directory(job['import_id'])
        parts = within(directory, 'parts')
        if not parts.is_dir():
            return
        if not any(parts.iterdir()):
            parts.rmdir()
            return
        for source in job['upload']['sources']:
            for position in source['parts']:
                path = self._part_path(job, source, int(position))
                if path.is_file():
                    path.unlink()
            parent = self._part_path(job, source, 0).parent
            self._remove_pending_parts(parent)
            if parent.is_dir() and not any(parent.iterdir()):
                parent.rmdir()
        if parts.is_dir() and not any(parts.iterdir()):
            parts.rmdir()

    def _inputs_ready(self, job, guard):
        fingerprints = job.get('input_fingerprints', {})
        if set(fingerprints) != set(job['intent']['sources']):
            return False
        directory = within(self.owner._directory(job['import_id']), 'inputs')
        if not directory.is_dir():
            return False
        found = set()
        for path in directory.rglob('*'):
            relative = path.relative_to(directory).as_posix()
            within(directory, relative)
            if path.is_file():
                found.add(relative)
        if found - set(job['intent']['sources']):
            raise GameAssetError('conflict', 'Native receiving directory contains unknown files')
        for source in job['upload']['sources']:
            path = within(directory, source['name'])
            expected = fingerprints[source['name']]
            if (expected.get('size') != source['size'] or not path.is_file()
                    or path.stat().st_size != source['size'] or _file_hash(path, guard, source['size']) != expected.get('sha256')):
                return False
        return True

    def _seal_library_stage(self, job, profile, guard, stage):
        """Validate a private contiguous copy before publishing the directory."""
        from .game_library import GameLibrary
        frozen = {item['name']: item for item in GameLibrary.validate_source(job)['files']}
        declared = {item.name: item for item in profile_files(profile)}
        found = set()
        for path in stage.rglob('*'):
            relative = path.relative_to(stage).as_posix()
            within(stage, relative)
            if path.is_file():
                found.add(relative)
        if found != set(frozen):
            raise GameAssetError('conflict', 'Library staging differs from the declared file set')
        fingerprints, completed, last = {}, 0, 0.0
        total = sum(item['size'] for item in frozen.values())
        for source in job['upload']['sources']:
            name = source['name']
            digest = sha256()
            with within(stage, name).open('rb') as stream:
                info = os.fstat(stream.fileno())
                if info.st_size != source['size'] or info.st_nlink != 1:
                    raise GameAssetError('upload_changed', 'Private library staging changed')
                for position in range(0, source['size'], PART_SIZE):
                    guard()
                    receipt = source['parts'][str(position)]
                    raw = stream.read(receipt['size'])
                    digest.update(raw)
                    part_hash = digest if source['size'] <= PART_SIZE else sha256(raw)
                    if len(raw) != receipt['size'] or part_hash.hexdigest() != receipt['sha256']:
                        raise GameAssetError('upload_changed', 'Private library part changed during sealing')
                    completed += len(raw)
                    if monotonic() - last >= .5:
                        job['progress'] = {'phase': 'seal', 'done': completed, 'total': total, 'source_name': name}
                        self.owner._save(job)
                        last = monotonic()
                if stream.read(1):
                    raise GameAssetError('upload_changed', 'Private library staging grew')
            actual = digest.hexdigest()
            if actual != frozen[name]['sha256']:
                raise GameAssetError('source_changed', 'Selected local source bytes changed')
            if declared[name].sha256 and actual != declared[name].sha256:
                raise GameAssetError('source_fingerprint', 'Archive does not match the selected game edition')
            fingerprints[name] = {'size': source['size'], 'sha256': actual}
        guard()
        inputs = within(self.owner._directory(job['import_id']), 'inputs')
        if inputs.exists():
            raise GameAssetError('conflict', 'Native archive directory already exists')
        job['input_fingerprints'] = fingerprints
        self.owner._save(job)
        os.rename(stage, inputs)

    def _assemble(self, job, profile, guard):
        directory = self.owner._directory(job['import_id'])
        self._clean_stages(directory)
        stage = within(directory, 'assembling-' + uuid4().hex)
        total = sum(source['size'] for source in job['upload']['sources'])
        if shutil.disk_usage(self.owner.root).free < total + _RESERVE:
            raise GameAssetError('disk_space', 'Not enough free disk space for native archive assembly')
        stage.mkdir()
        fingerprints, completed, last = {}, 0, 0.0
        declared = {source.name: source for source in profile_files(profile)}
        try:
            frozen_hashes = {}
            if job.get('source_transport') == 'library':
                from .game_library import GameLibrary
                frozen_hashes = {item['name']: item['sha256'] for item in GameLibrary.validate_source(job)['files']}
            for source in job['upload']['sources']:
                path = within(stage, source['name'])
                path.parent.mkdir(parents=True, exist_ok=True)
                digest = sha256()
                with path.open('xb') as output:
                    for position in range(0, source['size'], PART_SIZE):
                        guard()
                        receipt = source['parts'][str(position)]
                        # Verify the exact bytes being assembled, without a second full read.
                        part = self._part_path(job, source, position)
                        if part.exists():
                            if not part.is_file() or part.stat().st_size != receipt['size']:
                                raise GameAssetError('upload_changed', 'A committed native part was modified')
                            with part.open('rb') as input_stream:
                                raw = input_stream.read(receipt['size'] + 1)
                        else:
                            original = within(directory, 'inputs', source['name'])
                            if not original.is_file() or original.stat().st_size != source['size']:
                                raise GameAssetError('upload_incomplete', 'A committed native part is missing; resend this part')
                            with original.open('rb') as input_stream:
                                input_stream.seek(position)
                                raw = input_stream.read(receipt['size'])
                        if len(raw) != receipt['size'] or sha256(raw).hexdigest() != receipt['sha256']:
                            raise GameAssetError('upload_changed', 'Native part changed during assembly')
                        output.write(raw)
                        digest.update(raw)
                        completed += len(raw)
                        if monotonic() - last >= .5:
                            job['progress'] = {'phase': 'seal', 'done': completed, 'total': total, 'source_name': source['name']}
                            self.owner._save(job)
                            last = monotonic()
                    output.flush()
                    os.fsync(output.fileno())
                fingerprint = {'size': source['size'], 'sha256': digest.hexdigest()}
                expected = declared[source['name']].sha256
                if job.get('source_transport') == 'library':
                    if fingerprint['sha256'] != frozen_hashes[source['name']]:
                        raise GameAssetError('source_changed', 'Selected local source bytes changed')
                previous = job.get('input_fingerprints', {}).get(source['name'])
                if (expected and fingerprint['sha256'] != expected):
                    raise GameAssetError('source_fingerprint', 'Archive does not match the selected game edition')
                if previous is not None and previous != fingerprint:
                    raise GameAssetError('conflict', 'Frozen source archive fingerprint changed')
                fingerprints[source['name']] = fingerprint
            # Durable fingerprints precede input publication. Recovery validates
            # these exact bytes before deleting any received parts.
            job['input_fingerprints'] = fingerprints
            self.owner._save(job)
            inputs = within(directory, 'inputs')
            if not inputs.exists():
                os.rename(stage, inputs)
            else:
                found = {path.relative_to(inputs).as_posix() for path in inputs.rglob('*') if path.is_file()}
                if found - set(job['intent']['sources']):
                    raise GameAssetError('conflict', 'Native receiving directory contains unknown files')
                for source in job['upload']['sources']:
                    target = within(inputs, source['name'])
                    candidate = within(stage, source['name'])
                    if target.exists():
                        if not target.is_file() or _file_hash(target, guard, source['size']) != fingerprints[source['name']]['sha256']:
                            raise GameAssetError('upload_changed', 'Existing native archive differs from its frozen bytes')
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        os.rename(candidate, target)
        finally:
            if stage.exists():
                shutil.rmtree(stage)

    def _seal_job(self, identity):
        job = self.owner._load(identity)
        try:
            self._state(job)
            if job.get('source_transport') == 'library':
                from .game_library import GameLibrary
                GameLibrary.validate_source(job)
            guard = self.owner._guard(job)
            guard()
            from .vn_intake import job_profile
            profile = job_profile(self.owner.runtime, job)
            if profile_to_dict(profile) != job['profile']:
                raise GameAssetError('version', 'Pinned game profile changed before native sealing')
            if not self._inputs_ready(job, guard):
                stage = within(self.owner._directory(identity), 'parts', 'library')
                if job.get('source_transport') == 'library' and stage.is_dir():
                    self._seal_library_stage(job, profile, guard, stage)
                else:
                    self._assemble(job, profile, guard)
            job['upload']['sealed'] = True
            job['progress'] = {'phase': 'preparing'}
            self.owner._save(job)
            with self.owner.lock:
                self._remove_parts(job)
            self.owner._prepare(job, profile)
        except BaseException as error:
            if self.owner._pause_for_shutdown(job, error, 'receiving'):
                self.owner._worker_finished(identity)
            else:
                self.owner._failed(job, error)

    def can_resume_seal(self, job):
        self._state(job)
        return job['upload']['sealed'] or set(job.get('input_fingerprints', {})) == set(job['intent']['sources'])

    def upload(self, actor_id, values, uploads):
        """Internal seekable-fixture helper; the public API only accepts parts."""
        self.owner.authorize(actor_id)
        files = []
        for uploaded in uploads:
            stream = uploaded.stream
            position = stream.tell()
            stream.seek(0, io.SEEK_END)
            size = stream.tell()
            stream.seek(position)
            files.append({'name': uploaded.filename, 'size': size})
        result = self.begin(actor_id, dict(values) | {'files': files})
        for uploaded in uploads:
            source = next(item for item in files if item['name'] == uploaded.filename)
            uploaded.stream.seek(0)
            for position in range(0, source['size'], PART_SIZE):
                raw = uploaded.stream.read(min(PART_SIZE, source['size'] - position))
                result = self.part(actor_id, values['operation_id'], uploaded.filename, position, raw, sha256(raw).hexdigest())
        return self.seal(actor_id, values['operation_id']) if result['state'] not in ('ready', 'preparing') else result
