"""Explicit local image editing with private copies and durable command receipts.

The browser supplies identities, never native paths or command arguments. A
chosen program belongs to this account on this installation, not to a portable
project or its game executable binding. Imports use the ordinary graphics CAS.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sqlite3
import subprocess
from threading import Condition, RLock
import time

from scriptneko.domain.project_graphics import MAX_FILE_BYTES, digest, fields, identity, revision
from scriptneko.game_library.paths import GameLibraryPathError, open_readonly, file_identity, pinned_directory
from scriptneko.paths import within
from scriptneko.services.edits import Actor, EditError
from .local_game_native import WindowsExecutablePicker, pinned_executable, child_environment


TERMINAL = frozenset({'selected', 'opened', 'imported', 'discarded', 'cancelled', 'failed', 'uncertain'})
MESSAGES = {
    'unavailable': 'The local image editor is unavailable.',
    'program_required': 'Choose an image editor before opening a graphic.',
    'program_changed': 'The selected program changed. Choose it again.',
    'selection_failed': 'The image editor could not be selected.',
    'open_failed': 'The image editor could not be started.',
    'uncertain': 'The server stopped before confirming this command. Opening will not be repeated.',
    'import_failed': 'The saved image could not be imported.',
    'unchanged': 'Save changes to the working image before importing it.',
    'conflict': 'The graphic changed. Open its current version before importing changes.',
    'forbidden': 'Access to this local editing operation was revoked.',
    'invalid': 'The saved file must be a valid PNG or JPEG image.',
    'too_large': 'The saved image exceeds the graphics limit.',
    'unsafe_path': 'The local file is unavailable or uses a linked path.',
    'expired': 'The local editing session expired. Open the graphic again.',
    'discard_failed': 'The local working copy could not be discarded.',
}


def launch_image(program, image):
    """Only this adapter constructs arguments; callers retain the EXE lease."""
    return subprocess.Popen([str(program), str(image)], executable=str(program), shell=False,
        cwd=str(program.parent), env=child_environment(), close_fds=True,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0))


class LocalGraphicEditor:
    def __init__(self, directory, *, graphics, authorize, picker=None, launcher=None,
                 executable=pinned_executable, executor=None, supported=None, clock=time.time):
        self.directory = Path(directory).absolute()
        self.graphics, self._authorize = graphics, authorize
        self._picker = WindowsExecutablePicker() if picker is None else picker
        self._launcher, self._executable = launcher or launch_image, executable
        self._executor, self._owns_executor = executor, executor is None
        self._supported = os.name == 'nt' if supported is None else bool(supported)
        self._clock = clock
        self._lock = RLock()
        self._changed = Condition(self._lock)
        self._stopping, self._selecting = False, False
        self._running = set()
        if self._supported:
            if any(path.is_symlink() or path.is_junction() for path in (self.directory,*self.directory.parents)):
                raise EditError('unavailable',MESSAGES['unavailable'])
            self.directory.mkdir(mode=0o700,parents=True,exist_ok=True)
            within(self.directory.parent, self.directory.name)
            self._database = within(self.directory, 'operations.sqlite3')
            for suffix in ('','-journal','-wal','-shm'):
                within(self.directory,'operations.sqlite3'+suffix)
            if not self._database.exists():
                fd=os.open(self._database,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
                os.close(fd)
            with self._db() as db:
                db.executescript('''
                    CREATE TABLE IF NOT EXISTS programs(actor INTEGER PRIMARY KEY, record TEXT NOT NULL);
                    CREATE TABLE IF NOT EXISTS operations(
                        id TEXT PRIMARY KEY, actor INTEGER NOT NULL, project TEXT NOT NULL,
                        kind TEXT NOT NULL, fingerprint TEXT NOT NULL, intent TEXT NOT NULL,
                        receipt TEXT NOT NULL, created REAL NOT NULL);
                    CREATE INDEX IF NOT EXISTS editor_owner ON operations(actor,project);
                ''')
                for row in db.execute("SELECT id,kind,intent,receipt FROM operations WHERE json_extract(receipt,'$.state') IN ('selecting','opening','importing','discarding')"):
                    receipt = json.loads(row['receipt'])
                    failed=row['kind']=='selection' or (row['kind']=='import' and 'snapshot_sha256' not in json.loads(row['intent']))
                    receipt.update(state='failed' if failed else 'uncertain',revision=receipt['revision']+1,
                        error=self._error(('selection_failed' if row['kind']=='selection' else 'import_failed') if failed else 'uncertain'))
                    db.execute('UPDATE operations SET receipt=? WHERE id=?', (json.dumps(receipt), row['id']))

    @contextmanager
    def _db(self):
        for suffix in ('','-journal','-wal','-shm'):
            within(self.directory,'operations.sqlite3'+suffix)
        db = sqlite3.connect(self._database, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute('PRAGMA synchronous=FULL')
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _error(code):
        code = code if code in MESSAGES else 'unavailable'
        return dict(code=code, message=MESSAGES[code])

    def authorize(self, actor, project):
        if type(actor) is not int or not 0 < actor < (1 << 53):
            raise EditError('sign_in_required', 'Sign in to use the local image editor')
        identity(project)
        self._authorize(actor, project)
        self.graphics.authorize(Actor(actor), project, 'edit')

    def _ready(self):
        if not self._supported or self._stopping:
            raise EditError('unavailable', MESSAGES['unavailable'])

    @staticmethod
    def _program(record):
        return {'filename': Path(record['path']).name} if record else None

    def _selected(self, db, actor):
        row = db.execute('SELECT record FROM programs WHERE actor=?', (actor,)).fetchone()
        return json.loads(row['record']) if row else None

    def overview(self, actor, project):
        self.authorize(actor, project)
        with self._lock:
            if not self._supported or self._stopping:
                return dict(success=True, available=False, program=None)
            with self._db() as db:
                return dict(success=True, available=True, program=self._program(self._selected(db, actor)))

    @staticmethod
    def _owned(db, actor, project, operation):
        row = db.execute('SELECT * FROM operations WHERE id=? AND actor=? AND project=?', (operation, actor, project)).fetchone()
        if row is None:
            raise EditError('not_found', 'Local image operation not found')
        return row

    def status(self, actor, project, operation):
        self.authorize(actor, project)
        identity(operation)
        with self._lock:
            self._ready()
            with self._db() as db:
                return json.loads(self._owned(db, actor, project, operation)['receipt'])

    def _update(self, operation, **values):
        with self._changed:
            with self._db() as db:
                row = db.execute('SELECT receipt FROM operations WHERE id=?', (operation,)).fetchone()
                receipt = json.loads(row['receipt'])
                receipt.update(values, revision=receipt['revision']+1)
                db.execute('UPDATE operations SET receipt=? WHERE id=?', (json.dumps(receipt), operation))
            self._changed.notify_all()
            return receipt

    def _begin(self, actor, project, operation, kind, intent, worker, *, context=None):
        self.authorize(actor, project)
        identity(operation)
        fingerprint = digest([kind, project, intent])
        with self._changed:
            self._ready()
            self._expire_sessions()
            with self._db() as db:
                old = db.execute('SELECT * FROM operations WHERE id=?', (operation,)).fetchone()
                if old:
                    if old['actor']!=actor or old['project']!=project or old['kind']!=kind or old['fingerprint']!=fingerprint:
                        raise EditError('operation_conflict', 'This operation ID belongs to another command')
                    old_receipt=json.loads(old['receipt'])
                    if kind not in {'import','discard'} or old_receipt['state']!='uncertain':
                        return old_receipt
                    # Only a frozen import may resume explicitly with its same
                    # ID. Native picker/start commands never regain execution.
                    intent=json.loads(old['intent'])
                    if kind=='import' and 'snapshot_sha256' not in intent:
                        return old_receipt
                    context={'resume':True}
                    old_receipt.update(state='importing' if kind=='import' else 'discarding',revision=old_receipt['revision']+1,error=None)
                    db.execute('UPDATE operations SET receipt=? WHERE id=?',(json.dumps(old_receipt),operation))
                    receipt=old_receipt
                else:
                    receipt=None
                if receipt is None and db.execute('SELECT count(*) FROM operations').fetchone()[0] >= 10000:
                    raise EditError('too_large', 'Local editing operation history is full')
                if kind=='selection' and self._selecting:
                    raise EditError('busy', 'A local program picker is already open')
                if kind=='open':
                    if db.execute("""SELECT count(*) FROM operations o WHERE kind='open'
                        AND json_extract(receipt,'$.state') IN ('opening','opened','uncertain')
                        AND NOT EXISTS(SELECT 1 FROM operations i WHERE i.kind='import'
                            AND json_extract(i.intent,'$.session_id')=o.id AND json_extract(i.receipt,'$.state')='imported')""").fetchone()[0]>=64:
                        raise EditError('too_large', 'Too many local image sessions; import or close existing sessions')
                    if self._selected(db, actor) is None:
                        raise EditError('state', MESSAGES['program_required'])
                if kind in {'import','discard'}:
                    blocking=db.execute("""SELECT id,kind,receipt FROM operations WHERE id<>? AND actor=? AND project=?
                        AND kind IN ('import','discard') AND json_extract(intent,'$.session_id')=?
                        AND json_extract(receipt,'$.state') IN ('importing','uncertain','discarding','discarded')""",
                        (operation,actor,project,intent['session_id'])).fetchone()
                    if blocking:
                        raise EditError('busy','Reconcile the existing import or discard operation first')
                if receipt is None:
                    receipt = dict(success=True, operation_id=operation, kind=kind,
                        state={'selection':'selecting','open':'opening','import':'importing','discard':'discarding'}[kind], revision=1,
                        program=self._program(self._selected(db, actor)), error=None,
                        session_id=intent.get('session_id') if kind in {'import','discard'} else operation if kind=='open' else None,
                        version_id=None)
                    db.execute('INSERT INTO operations VALUES (?,?,?,?,?,?,?,?)',
                        (operation, actor, project, kind, fingerprint, json.dumps(intent), json.dumps(receipt), self._clock()))
            if kind=='selection':
                self._selecting=True
            self._running.add(operation)
            if self._executor is None:
                self._executor=ThreadPoolExecutor(max_workers=1, thread_name_prefix='scriptneko-image-editor')
            try:
                self._executor.submit(self._run, worker, actor, project, operation, intent, context)
            except BaseException:
                self._running.discard(operation)
                if kind=='selection':
                    self._selecting=False
                self._update(operation, state='failed', error=self._error('unavailable'))
                raise
            return receipt

    def select(self, actor, project, operation):
        self.authorize(actor, project)
        capture = getattr(self._picker, 'capture_context', None)
        context = capture() if callable(capture) else None
        return self._begin(actor, project, operation, 'selection', {}, self._select, context=context)

    def open(self, actor, project, body):
        required={'operation_id','graphic_id','version_id','expected_graphic_revision','expected_source_version_id'}
        fields(body, required, required)
        for key in ('operation_id','graphic_id','version_id','expected_source_version_id'):
            identity(body[key])
        revision(body['expected_graphic_revision'])
        return self._begin(actor, project, body['operation_id'], 'open',
            {key:value for key,value in body.items() if key!='operation_id'}, self._open)

    def import_saved(self, actor, project, session, operation):
        self.authorize(actor, project)
        identity(session); identity(operation)
        with self._lock:
            self._ready()
            with self._db() as db:
                old=db.execute('SELECT * FROM operations WHERE id=?',(operation,)).fetchone()
                if old:
                    if old['actor']!=actor or old['project']!=project or old['kind']!='import' or old['fingerprint']!=digest(['import',project,{'session_id':session}]):
                        raise EditError('operation_conflict','This operation ID belongs to another command')
                    receipt=json.loads(old['receipt'])
                    if receipt['state']!='uncertain':
                        return receipt
                origin = self._owned(db, actor, project, session)
                if origin['kind']!='open' or json.loads(origin['receipt'])['state'] not in {'opened','uncertain'}:
                    raise EditError('state', 'Open the graphic in the external editor first')
                # An imported session is immutable: retries use the first import
                # ID, never create another version from the same working copy.
                prior = db.execute("SELECT id FROM operations WHERE actor=? AND project=? AND kind='import' AND json_extract(intent,'$.session_id')=? AND json_extract(receipt,'$.state')!='failed'", (actor, project, session)).fetchone()
                if prior and prior['id']!=operation:
                    raise EditError('operation_conflict', 'This editing session already has an import operation')
        return self._begin(actor, project, operation, 'import', {'session_id':session}, self._import)

    def discard(self,actor,project,session,operation):
        self.authorize(actor,project)
        identity(session);identity(operation)
        with self._lock:
            self._ready()
            with self._db() as db:
                origin=self._owned(db,actor,project,session)
                if origin['kind']!='open' or json.loads(origin['receipt'])['state']=='opening':
                    raise EditError('state','Wait for the local editor operation to finish')
        return self._begin(actor,project,operation,'discard',{'session_id':session},self._discard)

    def _run(self, worker, actor, project, operation, intent, context):
        try:
            self.authorize(actor, project)
            self._ready()
            worker(actor, project, operation, intent, context)
        except EditError as error:
            code = error.code if error.code in MESSAGES else 'forbidden' if error.code in {'role_forbidden','disabled','not_found'} else 'unavailable'
            uncertain=self._kind(operation)=='import' and isinstance(context,dict) and context.get('resume') is True
            self._update(operation,state='uncertain' if uncertain else 'failed',error=self._error(code))
        except GameLibraryPathError:
            uncertain=self._kind(operation)=='import' and isinstance(context,dict) and context.get('resume') is True
            self._update(operation,state='uncertain' if uncertain else 'failed',error=self._error('unsafe_path'))
        except (OSError, ValueError, sqlite3.Error):
            kind=self._kind(operation)
            # An import may have committed to the canonical database before a
            # private-ledger failure. Its ID must never become replaceable.
            with self._db() as db:
                private=json.loads(db.execute('SELECT intent FROM operations WHERE id=?',(operation,)).fetchone()['intent'])
            uncertain=kind=='open' or (kind=='import' and 'snapshot_sha256' in private)
            self._update(operation,state='uncertain' if uncertain else 'failed',
                error=self._error('uncertain' if uncertain else {'selection':'selection_failed','open':'open_failed','discard':'discard_failed','import':'import_failed'}[kind]))
        except Exception:
            # A port failure must publish a bounded terminal outcome instead of
            # leaving a hidden Future exception and an endless progress stream.
            self._update(operation,state='uncertain',error=self._error('uncertain'))
        finally:
            with self._db() as db:
                row=db.execute('SELECT receipt FROM operations WHERE id=?',(operation,)).fetchone()
            if json.loads(row['receipt'])['state']=='failed':
                # Failed intake/start/import attempts have no canonical write;
                # release only this attempt's known staging files, not the
                # original session being edited by the user.
                for filename in ('image.png','image.jpg'):
                    try:
                        self._copy_path(operation,filename).unlink(missing_ok=True)
                    except (OSError,ValueError):
                        pass
            with self._changed:
                self._running.discard(operation)
                if self._kind(operation)=='selection':
                    self._selecting=False
                self._changed.notify_all()

    def _kind(self, operation):
        with self._db() as db:
            return db.execute('SELECT kind FROM operations WHERE id=?', (operation,)).fetchone()['kind']

    def _select(self, actor, project, operation, _intent, context):
        path = self._picker(context=context)
        if path is None:
            self._update(operation, state='cancelled')
            return
        with self._executable(path) as (_, record):
            self.authorize(actor, project)
            self._ready()
            with self._lock, self._db() as db:
                db.execute('INSERT INTO programs VALUES (?,?) ON CONFLICT(actor) DO UPDATE SET record=excluded.record', (actor, json.dumps(record)))
            self._update(operation, state='selected', program=self._program(record))

    def _copy_path(self, operation, filename):
        return within(self.directory, 'copies', identity(operation), filename)

    def _expire_sessions(self):
        """Bound abandoned copies, without recursively deleting any directory."""
        cutoff=self._clock()-7*24*60*60
        with self._db() as db:
            stale=list(db.execute("SELECT id,intent,receipt FROM operations o WHERE kind='open' AND created<? AND json_extract(receipt,'$.state') IN ('opened','uncertain','failed') AND coalesce(json_extract(receipt,'$.error.code'),'')!='expired' AND NOT EXISTS(SELECT 1 FROM operations i WHERE i.kind IN ('import','discard') AND json_extract(i.intent,'$.session_id')=o.id AND json_extract(i.receipt,'$.state') IN ('importing','uncertain','discarding'))",(cutoff,)))
            for row in stale:
                intent=json.loads(row['intent'])
                if 'filename' in intent:
                    try:
                        self._copy_path(row['id'],intent['filename']).unlink(missing_ok=True)
                    except (OSError,ValueError):
                        continue
                receipt=json.loads(row['receipt'])
                receipt.update(state='failed',revision=receipt['revision']+1,error=self._error('expired'))
                db.execute('UPDATE operations SET receipt=? WHERE id=?',(json.dumps(receipt),row['id']))

    def _write_copy(self, operation, filename, data):
        path = self._copy_path(operation, filename)
        path.parent.mkdir(parents=True, exist_ok=True)
        with pinned_directory(path.parent):
            with path.open('xb') as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
        return path

    def _read_copy(self, operation, filename):
        with open_readonly(self.directory, 'copies/'+identity(operation)+'/'+filename, prevent_changes=True) as stream:
            before = dict(file_identity(stream))
            if before['size']>MAX_FILE_BYTES:
                raise EditError('too_large', MESSAGES['too_large'])
            content = stream.read(MAX_FILE_BYTES+1)
            if len(content)>MAX_FILE_BYTES or before!=dict(file_identity(stream)):
                raise EditError('conflict', 'The image is still being saved; retry after saving finishes')
            return content

    def _open(self, actor, project, operation, intent, _context):
        identity_actor=Actor(actor)
        snapshot=self.graphics.local_edit_snapshot(identity_actor,project,**intent)
        data,mime,checksum=snapshot['content'],snapshot['mime'],snapshot['sha256']
        filename='image.png' if mime=='image/png' else 'image.jpg'
        self.graphics.images.prepare(BytesIO(data),filename)
        path=self._write_copy(operation, filename, data)
        frozen=intent|dict(filename=filename,initial_sha256=checksum,locale=snapshot['locale'])
        with self._lock, self._db() as db:
            program=self._selected(db,actor)
            # The request fingerprint covers user intent; the persisted intent
            # also stores private immutable evidence for explicit later import.
            db.execute('UPDATE operations SET intent=? WHERE id=?', (json.dumps(frozen),operation))
        with self._executable(program['path']) as (executable,current):
            if current!=program:
                raise EditError('program_changed', MESSAGES['program_changed'])
            self.authorize(actor,project)
            self._ready()
            with pinned_directory(path.parent):
                self._launcher(executable,path)
        self._update(operation,state='opened',program=self._program(program))

    def _import(self, actor, project, operation, intent, _context):
        session=intent['session_id']
        with self._db() as db:
            original=self._owned(db,actor,project,session)
            frozen=json.loads(original['intent'])
        if 'filename' not in frozen:
            raise EditError('state','The external image was not prepared')
        if 'snapshot_sha256' in intent:
            data=self._read_copy(operation,frozen['filename'])
            if sha256(data).hexdigest()!=intent['snapshot_sha256']:
                raise EditError('conflict','The frozen import image changed')
        else:
            data=self._read_copy(session,frozen['filename'])
            checksum=sha256(data).hexdigest()
            if checksum==frozen['initial_sha256']:
                raise EditError('unchanged',MESSAGES['unchanged'])
            # Validate before freezing a receipt, leaving a failed attempt safe
            # to replace explicitly after the user saves a valid PNG/JPEG.
            self.graphics.images.prepare(BytesIO(data),frozen['filename'])
            self._write_copy(operation,frozen['filename'],data)
            intent=intent|dict(snapshot_sha256=checksum)
            with self._lock,self._db() as db:
                db.execute('UPDATE operations SET intent=? WHERE id=?',(json.dumps(intent),operation))
        values=dict(operation_id=operation,expected_revision=frozen['expected_graphic_revision'],kind='localized',
            locale=frozen['locale'],source_version_id=frozen['expected_source_version_id'])
        self.authorize(actor,project)
        result=self.graphics.upload_version(Actor(actor),project,frozen['graphic_id'],values,BytesIO(data),frozen['filename'])
        self._update(operation,state='imported',version_id=result['version']['id'])
        # Only our two known files are removed; never recurse into editor files
        # or follow replacement links. Durable imported receipts remain usable.
        for owner in (operation,session):
            try:
                self._copy_path(owner,frozen['filename']).unlink(missing_ok=True)
            except (OSError,ValueError):
                pass

    def _discard(self,actor,project,operation,intent,_context):
        session=intent['session_id']
        self.authorize(actor,project)
        with self._db() as db:
            original=self._owned(db,actor,project,session)
            frozen=json.loads(original['intent'])
            prior=list(db.execute("SELECT id FROM operations WHERE kind='import' AND actor=? AND project=? AND json_extract(intent,'$.session_id')=? AND json_extract(receipt,'$.state')='failed'",(actor,project,session)))
        if 'filename' in frozen:
            for owner in [session]+[row['id'] for row in prior]:
                self._copy_path(owner,frozen['filename']).unlink(missing_ok=True)
        self._update(session,state='discarded')
        self._update(operation,state='discarded')

    def events(self, actor, project, operation, *, heartbeat=15):
        seen=0
        while True:
            with self._changed:
                receipt=self.status(actor,project,operation)
                if receipt['revision']<=seen:
                    if receipt['state'] in TERMINAL:
                        return
                    self._changed.wait(timeout=heartbeat)
                    receipt=self.status(actor,project,operation)
            if receipt['revision']>seen:
                seen=receipt['revision']
                yield receipt
            else:
                yield None
            if receipt['state'] in TERMINAL:
                return

    def stop(self):
        with self._changed:
            self._stopping=True
            self._changed.notify_all()
        cancel=getattr(self._picker,'cancel',None)
        if callable(cancel):
            cancel()
        if self._owns_executor and self._executor:
            self._executor.shutdown(wait=False,cancel_futures=True)
