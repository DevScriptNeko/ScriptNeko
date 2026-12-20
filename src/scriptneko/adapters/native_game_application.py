"""Durable local application jobs over the canonical native export pipeline.

Only the remembered, native-selected installation is writable. HTTP supplies an
operation ID and explicit application choices, never paths or file write lists.
"""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
from threading import Condition, RLock
from time import monotonic, time

from scriptneko.game_assets.contracts import GameAssetError, MAX_GAME_SOURCES
from scriptneko.paths import within
from scriptneko.services.projects import ProjectError
from .local_game_launcher import application_launch_id


TERMINAL = frozenset({'completed', 'failed', 'recovery_required', 'cancelled'})
_MESSAGES = {
    'unavailable': 'Local application was interrupted or is unavailable.',
    'forbidden': 'Local application access was revoked.',
    'not_found': 'Local application is no longer available.',
    'export_failed': 'The verified native export did not finish successfully.',
    'bc1_alpha_ambiguous': 'Transparency is not supported for this BC1 image.',
    'bc1_palette_unsupported': 'This image contains colors outside their original BC1 block palette.',
    'binding_changed': 'The native source binding changed during preparation.',
    'location_changed': 'The selected game installation changed. Reload its location before applying.',
    'wrong_folder': 'The selected directory does not contain the expected game files.',
    'source_changed': 'Installed game files changed outside the verified application state.',
    'directory_changed': 'The remembered game directory changed. Select it again.',
    'output_mismatch': 'Exported file integrity could not be verified.',
    'permission_denied': 'The selected game directory is not writable.',
    'storage_full': 'There is not enough free space for application and recovery.',
    'busy': 'Another game operation is active.',
    'recovery_required': 'Reconcile the interrupted application before changing this installation.',
    'foreign_recovery_required': 'Recover the existing browser application from its original browser before proceeding.',
    'invalid_state': 'The installed application state could not be verified.',
    'invalid_journal': 'The installed recovery journal could not be verified.',
    'reconciled': 'The interrupted operation was reconciled without repeating its command.',
    'failed': 'The local game application could not be completed.',
    'launch_failed': 'The translation was applied, but the game could not be started.',
    'launch_uncertain': 'The translation was applied, but game launch could not be confirmed. Start it explicitly if needed.',
}


def _identity(value):
    if type(value) is not str or re.fullmatch('[a-f0-9]{32}', value) is None:
        raise GameAssetError('invalid', 'Canonical project and operation IDs required')
    return value


class NativeGameApplications:
    def __init__(self, directory, runtime, *, engine=None, executor=None):
        from scriptneko.game_application.native import NativeGameApplication
        self.runtime, self.directory = runtime, Path(directory).absolute()
        self.engine = engine if engine is not None else NativeGameApplication()
        self.pool = executor if executor is not None else runtime.executor(1)
        self.lock = RLock()
        self.changed = Condition(self.lock)
        self.running = set()
        self.cancellations = set()
        self.stopping = False
        if any(path.is_symlink() or path.is_junction() for path in (self.directory, *self.directory.parents)):
            raise GameAssetError('unavailable', 'Local application storage is unavailable')
        self.directory.mkdir(parents=True, exist_ok=True)
        self.database = within(self.directory, 'operations.sqlite3')
        with self._db() as connection:
            connection.executescript('''
                CREATE TABLE IF NOT EXISTS operations(
                    operation_id TEXT PRIMARY KEY,actor INTEGER NOT NULL,project_id TEXT NOT NULL,
                    state TEXT NOT NULL,record TEXT NOT NULL,created REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS application_owner ON operations(actor,project_id,state);
            ''')
            for row in connection.execute('SELECT record FROM operations'):
                job = json.loads(row['record'])
                dirty = any(name not in job for name in ('launch_game', 'launch', 'include_images', 'cancellation_requested', 'commit_started'))
                job.setdefault('launch_game', False)
                job.setdefault('launch', None)
                job.setdefault('include_images', True)
                job.setdefault('cancellation_requested', False)
                job.setdefault('commit_started', False)
                if job['cancellation_requested']:
                    self.cancellations.add(job['operation_id'])
                if job['state'] == 'launching':
                    self._interrupted_launch(job)
                    dirty = True
                elif job['state'] in {'preparing', 'running'}:
                    self._interrupted_work(job)
                    job['revision'] += 1
                    dirty = True
                if dirty:
                    self._save(connection, job)

    @contextmanager
    def _db(self):
        for suffix in ('', '-journal', '-wal', '-shm'):
            within(self.directory, 'operations.sqlite3' + suffix)
        connection = sqlite3.connect(self.database, timeout=5, isolation_level='IMMEDIATE')
        connection.row_factory = sqlite3.Row
        try:
            connection.execute('PRAGMA synchronous=FULL')
            connection.execute('PRAGMA journal_mode=DELETE')
            with connection:
                yield connection
        finally:
            connection.close()

    def _authorize(self, actor, project):
        if type(actor) is not int or actor <= 0:
            raise GameAssetError('unauthenticated', 'Active local administrator required')
        _identity(project)
        self.runtime.game_asset_projects.authorize(actor, project)

    def _guard(self, actor, project):
        self._authorize(actor, project)
        if self.stopping or self.runtime.closing.is_set():
            raise GameAssetError('unavailable', _MESSAGES['unavailable'])

    @staticmethod
    def _error(code):
        code = code if code in _MESSAGES else 'failed'
        return {'code': code, 'message': _MESSAGES[code]}

    @staticmethod
    def _public(job):
        return {name: job[name] for name in ('success', 'operation_id', 'kind', 'state', 'revision', 'progress', 'result', 'error', 'launch_game', 'launch', 'include_images', 'cancellation_requested')}

    @staticmethod
    def _export_failure(code):
        # Preserve actionable known causes, never a plugin's raw message/path.
        if code == 'disk_space':
            return 'storage_full'
        return code if code in ('bc1_alpha_ambiguous', 'bc1_palette_unsupported') else 'export_failed'

    def _diagnostic_projection(self, actor, project, job):
        value = self._public(job)
        if job['state'] != 'failed' or (job.get('error') or {}).get('code') != 'export_failed':
            return value
        identity = sha256(('local-application-export:' + job['operation_id']).encode()).hexdigest()[:32]
        try:
            cause = self.runtime.game_asset_exports.failure_code(actor, project, identity)
        except (GameAssetError, ProjectError) as error:
            if error.code in {'forbidden', 'unauthenticated'}:
                raise
            return value
        except (OSError, sqlite3.Error, ValueError):
            return value
        code = self._export_failure(cause)
        if code != 'export_failed':
            value['error'] = self._error(code)
        return value

    def _launch_outcome(self, operation, state, error=None):
        return {'operation_id': application_launch_id(operation), 'state': state,
                'error': self._error(error) if error else None}

    def _interrupted_launch(self, job):
        # Filesystem commit was already verified and durably acknowledged. An
        # interrupted handoff must never schedule another process on read/startup.
        job.update(state='completed', error=None, revision=job['revision'] + 1,
                   progress={'phase': 'completed', 'done': 1, 'total': 1},
                   launch=self._launch_outcome(job['operation_id'], 'uncertain', 'launch_uncertain'))

    def _interrupted_work(self, job):
        if job['cancellation_requested'] and not job.get('root'):
            job.update(state='cancelled', error=None, progress={'phase': 'cancelled'})
        else:
            job['state'] = 'recovery_required' if job.get('root') else 'failed'
            job['error'] = self._error('recovery_required' if job.get('root') else 'unavailable')

    @staticmethod
    def _save(connection, job):
        connection.execute('UPDATE operations SET state=?,record=? WHERE operation_id=?',
                           (job['state'], json.dumps(job), job['operation_id']))

    def _owned(self, connection, actor, project, operation):
        row = connection.execute('SELECT * FROM operations WHERE operation_id=?', (_identity(operation),)).fetchone()
        if row is None or row['actor'] != actor or row['project_id'] != project:
            raise GameAssetError('not_found', 'Local application operation not found')
        job = json.loads(row['record'])
        if job['state'] not in TERMINAL and operation not in self.running:
            if job['state'] == 'launching':
                self._interrupted_launch(job)
            else:
                self._interrupted_work(job)
                job['revision'] += 1
            self._save(connection, job)
        return job

    def pending(self, actor, project, *, exclude_operation=None):
        self._authorize(actor, project)
        if exclude_operation is not None:
            _identity(exclude_operation)
        with self.lock, self._db() as connection:
            if connection.execute("SELECT 1 FROM operations WHERE actor=? AND project_id=? AND state IN ('preparing','running','launching','recovery_required') AND (? IS NULL OR operation_id<>?) LIMIT 1",
                                  (actor, project, exclude_operation, exclude_operation)).fetchone() is not None:
                return True
            others = [json.loads(row['record']) for row in connection.execute(
                "SELECT record FROM operations WHERE state IN ('running','launching','recovery_required') AND (? IS NULL OR NOT(operation_id=? AND actor=? AND project_id=?))",
                (exclude_operation, exclude_operation, actor, project))]
        # Do not hold our ledger lock while entering the launcher's binding lock.
        # Other projects/accounts can refer to the same physical installation.
        if not others:
            return False
        root = self.runtime.game_launcher.get_directory(actor, project)
        if root is None:
            return False
        from .local_game_native import pinned_directory
        with pinned_directory(root) as (selected, evidence):
            for other in others:
                if (other.get('root_identity') == evidence['identity']
                        or other.get('root') and (selected.is_relative_to(Path(other['root']))
                                                or Path(other['root']).is_relative_to(selected))):
                    return True
        return False

    def begin(self, actor, project, operation, *, location_revision, backup=True, recover=False, launch_game=False, include_images=True):
        self._guard(actor, project)
        _identity(operation)
        if type(location_revision) is not str or re.fullmatch('[a-f0-9]{64}', location_revision) is None:
            raise GameAssetError('invalid', 'Current game installation revision required')
        if any(type(value) is not bool for value in (backup, recover, launch_game, include_images)) or recover and launch_game:
            raise GameAssetError('invalid', 'Explicit boolean application choices required')
        kind = 'recover' if recover else 'apply'
        # Never enter the launcher while holding our ledger lock: its mutation
        # guard enters pending() in the opposite direction. Existing receipts
        # remain readable even if an EXE was subsequently cleared or changed.
        with self.lock, self._db() as connection:
            existing = connection.execute('SELECT 1 FROM operations WHERE operation_id=?', (operation,)).fetchone()
        if launch_game and existing is None:
            location = self.runtime.game_launcher.location(actor, project)
            if not location.get('executable'):
                raise GameAssetError('executable_required', 'Choose the game executable before applying and launching.')
            if location.get('revision') != location_revision:
                raise GameAssetError('location_changed', _MESSAGES['location_changed'])
        with self.changed:
            with self._db() as connection:
                if connection.execute('SELECT 1 FROM operations WHERE operation_id=?', (operation,)).fetchone():
                    prior = self._owned(connection, actor, project, operation)
                    if (prior['kind'] != kind or prior['backup'] != backup or prior['location_revision'] != location_revision
                            or prior['launch_game'] != launch_game or not recover and prior['include_images'] != include_images):
                        raise GameAssetError('conflict', 'Operation ID is bound to another application intent')
                    return self._public(prior)
                states = connection.execute("SELECT state FROM operations WHERE actor=? AND project_id=? AND state IN ('preparing','running','launching','recovery_required')",
                                            (actor, project)).fetchall()
                if any(row['state'] != 'recovery_required' or not recover for row in states):
                    raise GameAssetError('conflict', _MESSAGES['recovery_required'])
                if len(self.running) >= 2 or connection.execute('SELECT count(*) FROM operations').fetchone()[0] >= 100000:
                    raise GameAssetError('limit', 'Local application operation limit reached')
                if recover:
                    # Recovery consumes only the existing filesystem journal.
                    # Retain its historical choice for display; it never selects
                    # new graphics or exports a second set of replacement bytes.
                    prior = connection.execute("SELECT record FROM operations WHERE actor=? AND project_id=? AND state='recovery_required' ORDER BY created DESC,operation_id DESC LIMIT 1",
                                               (actor, project)).fetchone()
                    include_images = json.loads(prior['record']).get('include_images', True) if prior else True
                job = {'success': True, 'operation_id': operation, 'actor': actor, 'project_id': project,
                       'kind': kind, 'backup': backup, 'location_revision': location_revision, 'state': 'preparing', 'revision': 1,
                       'launch_game': launch_game, 'launch': None, 'include_images': include_images,
                       'cancellation_requested': False, 'commit_started': False,
                       'progress': {'phase': 'validating' if recover else 'exporting'},
                       'result': None, 'error': None, 'root': None, 'root_identity': None}
                connection.execute('INSERT INTO operations VALUES(?,?,?,?,?,?)',
                                   (operation, actor, project, job['state'], json.dumps(job), time()))
            self.running.add(operation)
            try:
                self.pool.submit(self._work, actor, project, operation)
            except Exception:
                self.running.discard(operation)
                self._update(actor, project, operation, state='failed', error=self._error('unavailable'))
            self.changed.notify_all()
            return self._public(job)

    def _update(self, actor, project, operation, **values):
        with self.changed, self._db() as connection:
            job = self._owned(connection, actor, project, operation)
            job.update(values)
            job['revision'] += 1
            self._save(connection, job)
            self.changed.notify_all()
            return job

    def cancel(self, actor, project, operation):
        self._guard(actor, project)
        with self.changed, self._db() as connection:
            job = self._owned(connection, actor, project, operation)
            if job['kind'] != 'apply':
                raise GameAssetError('conflict', 'Recovery cannot be cancelled')
            if job['state'] in TERMINAL or job['state'] == 'launching' or job['commit_started']:
                return self._public(job)
            if not job['cancellation_requested']:
                job.update(cancellation_requested=True, revision=job['revision'] + 1)
                self._save(connection, job)
                self.cancellations.add(operation)
            self.changed.notify_all()
        # Never take the export lock while holding our ledger lock. Wake its
        # observer immediately; that worker waits for terminal child ACK before
        # publishing cancelled and releasing the installation lease.
        with self.runtime.game_asset_projects.changed:
            self.runtime.game_asset_projects.changed.notify_all()
        return self._public(job)

    def _checkpoint(self, actor, project, operation, phase):
        with self.changed:
            if operation in self.cancellations:
                raise GameAssetError('aborted', 'Local application cancellation requested')
            if phase != 'committing':
                return
            self._guard(actor, project)
            with self._db() as connection:
                job = self._owned(connection, actor, project, operation)
                if job['cancellation_requested']:
                    raise GameAssetError('aborted', 'Local application cancellation requested')
                job.update(commit_started=True, progress={'phase': 'committing'}, revision=job['revision'] + 1)
                self._save(connection, job)
            self.changed.notify_all()

    def _export(self, actor, project, operation, progress, *, include_images):
        identity = sha256(('local-application-export:' + operation).encode()).hexdigest()[:32]
        exports, imports = self.runtime.game_asset_exports, self.runtime.game_asset_projects
        self._checkpoint(actor, project, operation, 'exporting')
        value = exports.prepare(actor, project, identity, include_images=include_images)
        while True:
            if operation in self.cancellations:
                value = exports.cancel(actor, project, identity)
                if value['state'] not in {'preparing', 'cancelling'}:
                    raise GameAssetError('aborted', 'Native export cancellation acknowledged')
            if value['state'] not in {'preparing', 'cancelling'}:
                break
            self._guard(actor, project)
            progress({'phase': 'exporting', **{name: value.get('progress', {}).get(name) for name in ('done', 'total')}})
            with imports.changed:
                fresh = exports.status(actor, identity)
                if (fresh['state'] in {'preparing', 'cancelling'} and fresh['revision'] == value['revision']
                        and (operation not in self.cancellations or fresh['state'] == 'cancelling')):
                    imports.changed.wait(timeout=15)
                value = exports.status(actor, identity)
        if value['state'] != 'ready':
            code = self._export_failure((value.get('error') or {}).get('code'))
            raise GameAssetError(code, _MESSAGES[code])
        return identity, value

    def _complete(self, actor, project, operation, result, *, recover, launch=None):
        with self.changed, self._db() as connection:
            job = self._owned(connection, actor, project, operation)
            if job['state'] == 'completed':
                return
            if recover:
                for row in connection.execute("SELECT record FROM operations WHERE actor=? AND project_id=? AND state='recovery_required' AND operation_id<>?", (actor, project, operation)).fetchall():
                    old = json.loads(row['record'])
                    old.update(state='failed', error=self._error('reconciled'), revision=old['revision'] + 1)
                    self._save(connection, old)
            job.update(state='completed', result=result, error=None, launch=launch, revision=job['revision'] + 1,
                       progress={'phase': 'completed', 'done': 1, 'total': 1})
            self._save(connection, job)
            self.changed.notify_all()

    def _work(self, actor, project, operation):
        from .local_game_native import pinned_directory
        root, plan, committed_result, launch_result = None, None, None, None
        last_paint, last_phase = 0., ''

        def progress(value):
            nonlocal last_paint, last_phase
            self._guard(actor, project)
            phase = value.get('phase', 'validating')
            if phase == 'completed' and job['launch_game']:
                return  # Final completion is published only after launch outcome.
            now = monotonic()
            if phase == last_phase and now - last_paint < .1:
                return
            last_paint, last_phase = now, phase
            safe = {'phase': phase if phase in {'exporting', 'checking', 'validating', 'staging', 'backup', 'rolling_back', 'applying', 'committing', 'launching', 'completed', 'recovery_required'} else 'checking'}
            for name in ('done', 'total'):
                number = value.get(name)
                if type(number) is int and 0 <= number < 2**63:
                    safe[name] = number
            self._update(actor, project, operation, progress=safe)

        try:
            self._guard(actor, project)
            with self.lock, self._db() as connection:
                job = self._owned(connection, actor, project, operation)
            if job['state'] in TERMINAL:
                return
            self._checkpoint(actor, project, operation, 'validating')
            with self.runtime.game_launcher.lease_directory(actor, project, expected_revision=job['location_revision']) as selected:
                with pinned_directory(selected) as (root, evidence):
                    # A crash releases in-process leases, not the durable duty
                    # to recover an interrupted overlapping installation.
                    with self.lock, self._db() as connection:
                        for row in connection.execute("SELECT record FROM operations WHERE operation_id<>? AND state IN ('running','launching','recovery_required')", (operation,)):
                            other = json.loads(row['record'])
                            if job['kind'] == 'recover' and other['actor'] == actor and other['project_id'] == project:
                                continue
                            prior_root = other.get('root')
                            if (other.get('root_identity') == evidence['identity']
                                    or prior_root and (root.is_relative_to(Path(prior_root))
                                                       or Path(prior_root).is_relative_to(root))):
                                raise GameAssetError('busy', 'Recover the overlapping game installation before proceeding')
                    # Recovery is tied to the exact directory identity of the
                    # interrupted operation, never just an equally named path.
                    if job['kind'] == 'recover':
                        with self.lock, self._db() as connection:
                            for row in connection.execute("SELECT record FROM operations WHERE actor=? AND project_id=? AND state='recovery_required'", (actor, project)):
                                old = json.loads(row['record'])
                                if old.get('root_identity') and old['root_identity'] != evidence['identity']:
                                    raise GameAssetError('source_changed', 'Recovery belongs to another selected directory')
                    self._update(actor, project, operation, state='running', root=str(root), root_identity=evidence['identity'])
                    plan = self.runtime.game_asset_exports.application_plan(actor, project)
                    if job['kind'] == 'recover':
                        result = self.engine.recover(root, plan, on_progress=progress)
                    else:
                        inspection = self.engine.inspect(root, plan)
                        if inspection['pending']:
                            raise GameAssetError('recovery_required', _MESSAGES['recovery_required'])
                        export_id, ready = self._export(actor, project, operation, progress, include_images=job['include_images'])
                        fresh = self.runtime.game_asset_exports.application_plan(actor, project)
                        if (fresh['fingerprint'] != plan['fingerprint'] or ready['source_import_id'] != plan['source_import_id']
                                or ready.get('selection', {}).get('include_images') is not job['include_images']):
                            raise GameAssetError('binding_changed', _MESSAGES['binding_changed'])
                        outputs = []
                        for output in ready['outputs']:
                            self._guard(actor, project)
                            path, verified = self.runtime.game_asset_exports.file(actor, project, export_id, output['name'])
                            if verified != output:
                                raise GameAssetError('output_mismatch', _MESSAGES['output_mismatch'])
                            outputs.append(verified | {'path': path})
                        self._guard(actor, project)
                        result = self.engine.run(root, fresh, outputs, operation,
                                                 backup=job['backup'], on_progress=progress,
                                                 checkpoint=lambda phase: self._checkpoint(actor, project, operation, phase))
                    committed_result = self._safe_result(result)
                    if job['launch_game']:
                        self._update(actor, project, operation, state='launching', result=committed_result,
                                     progress={'phase': 'launching'}, error=None)
                    else:
                        self._complete(actor, project, operation, committed_result, recover=job['kind'] == 'recover')
            # Do not start a process until every write lease and pinned root has
            # closed. Only this explicit, committed job may bypass its own busy
            # record; all other jobs and installation leases remain authoritative.
            if job['launch_game']:
                launch_result = self._launch_game(actor, project, operation, job)
                self._complete(actor, project, operation, committed_result, recover=False, launch=launch_result)
        except Exception as error:
            if committed_result is not None:
                # A failed database acknowledgement cannot turn a verified
                # completed filesystem transaction into a reported failure.
                try:
                    outcome = (launch_result or self._launch_outcome(operation, 'uncertain', 'launch_uncertain')) if job['launch_game'] else None
                    self._complete(actor, project, operation, committed_result, recover=job['kind'] == 'recover', launch=outcome)
                except (sqlite3.Error, OSError):
                    pass
                return
            code = getattr(error, 'code', 'failed')
            pending = code in {'recovery_required', 'foreign_recovery_required', 'invalid_journal'}
            if root is not None and plan is not None:
                try:
                    pending = pending or self.engine.inspect(root, plan)['pending']
                except Exception:
                    pending = True
            try:
                cancelled = code == 'aborted' and operation in self.cancellations and not pending
                self._update(actor, project, operation, state='recovery_required' if pending else 'cancelled' if cancelled else 'failed',
                             error=None if cancelled else self._error(code),
                             **({'progress': {'phase': 'cancelled'}} if cancelled else {}))
            except (sqlite3.Error, OSError):
                # The durable pre-write intent remains unresolved. A read/startup
                # reconciles it; no retry of this ID ever schedules game writes.
                pass
        finally:
            with self.changed:
                self.running.discard(operation)
                self.changed.notify_all()

    def _launch_game(self, actor, project, operation, job):
        child = application_launch_id(operation)
        launcher = self.runtime.game_launcher
        waiting = False
        try:
            self._guard(actor, project)
            receipt = launcher.launch_after_application(actor, project, child,
                expected_revision=job['location_revision'], application_id=operation)
            if receipt['state'] == 'launching':
                waiting = True
                for event in launcher.events(actor, project, child):
                    self._guard(actor, project)
                    if event is not None:
                        receipt = event
                    if receipt['state'] in {'launched', 'failed', 'uncertain'}:
                        break
            state = receipt.get('state')
            if receipt.get('operation_id') != child or receipt.get('kind') != 'launch' or state not in {'launched', 'failed', 'uncertain'}:
                return self._launch_outcome(operation, 'uncertain', 'launch_uncertain')
            return self._launch_outcome(operation, state,
                None if state == 'launched' else 'launch_uncertain' if state == 'uncertain' else 'launch_failed')
        except ProjectError:
            return self._launch_outcome(operation, 'uncertain' if waiting else 'failed',
                                        'launch_uncertain' if waiting else 'launch_failed')
        except Exception:
            return self._launch_outcome(operation, 'uncertain', 'launch_uncertain')

    @staticmethod
    def _safe_result(value):
        if type(value) is not dict or value.get('status') not in {'completed', 'recovered', 'none'}:
            raise GameAssetError('failed', 'Native application result is invalid')
        result = {'status': value['status']}
        for key in ('changed', 'backup', 'cleanupPending', 'operationId'):
            if key not in value:
                continue
            item = value[key]
            if ((key == 'changed' and type(item) is int and 0 <= item <= MAX_GAME_SOURCES)
                    or (key in {'backup', 'cleanupPending'} and type(item) is bool)
                    or (key == 'operationId' and type(item) is str and re.fullmatch('[a-f0-9]{32}', item))):
                result[key] = item
            else:
                raise GameAssetError('failed', 'Native application result is invalid')
        return result

    def _status_job(self, actor, project, operation):
        self._authorize(actor, project)
        with self.lock, self._db() as connection:
            return self._owned(connection, actor, project, operation)

    def status(self, actor, project, operation):
        return self._diagnostic_projection(actor, project, self._status_job(actor, project, operation))

    def latest(self, actor, project):
        self._authorize(actor, project)
        with self.lock, self._db() as connection:
            row = connection.execute('SELECT operation_id FROM operations WHERE actor=? AND project_id=? ORDER BY created DESC,operation_id DESC LIMIT 1',
                                     (actor, project)).fetchone()
            job = self._owned(connection, actor, project, row['operation_id']) if row else None
        return self._diagnostic_projection(actor, project, job) if job else None

    def events(self, actor, project, operation):
        revision = 0
        while not self.stopping:
            with self.changed:
                value = self._status_job(actor, project, operation)
                if value['revision'] == revision and value['state'] not in TERMINAL:
                    self.changed.wait(timeout=15)
                    value = self._status_job(actor, project, operation)
            # Child diagnostics must never take the native export lock while we
            # hold our own ledger/condition lock, nor resume an export on read.
            value = self._diagnostic_projection(actor, project, value)
            if value['revision'] != revision:
                revision = value['revision']
                yield value
            elif value['state'] not in TERMINAL:
                yield None
            if value['state'] in TERMINAL:
                return

    def stop(self):
        with self.changed:
            self.stopping = True
            self.changed.notify_all()
        with self.runtime.game_asset_projects.changed:
            self.runtime.game_asset_projects.changed.notify_all()
