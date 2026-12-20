# SPDX-License-Identifier: GPL-3.0-only
"""Bounded preloading for large native imports, before any asset is visible.

The existing project blob table is content-addressed. Only ordinary publication
creates graphics, versions, receipts or events. A private job marker precedes
the first insert so cancellation and restart can reclaim unadopted bytes.
"""
from contextlib import contextmanager
from hashlib import sha256
import json
import re
from queue import Full, Queue
from threading import Lock, Thread

from scriptneko.domain.project_graphics import MAX_FILE_BYTES, MAX_GLOBAL_BYTES
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.services.edits import Actor
from scriptneko.services.projects import ProjectsService

from . import native_graphic_capacity as capacity
from .image_validation import validate_upload
from .native_game_binding import validate_project_context
from .persistence.project_graphics import native_graphics_writer


MIN_IMAGES = 512


def _identity(project, import_id, digest):
    return sha256(f'native-blob\0{project}\0{import_id}\0{digest}'.encode()).hexdigest()[:32]


def reclaim(runtime, job):
    """Only our deterministic IDs with no committed version can be reclaimed."""
    if not job.get('preloaded_graphics') or job['state'] == 'ready':
        return
    _reclaim(runtime, job['project']['id'], job['import_id'])


def reclaim_missing_journals(runtime, root):
    # A restored installation DB can outlive its game_assets directory.
    # Recover only a project with an explicit native binding, using exactly
    # the same operation-specific IDs and version checks as on cancellation.
    with runtime.project_work() as work:
        projects = list(work.connection.execute(
            '''SELECT id,metadata FROM projects WHERE instr(metadata, '"_game_assets_import"') > 0'''))
    for project, raw in projects:
        metadata = json.loads(raw)
        import_id = metadata.get('_game_assets_import') if isinstance(metadata, dict) else None
        if (isinstance(import_id, str) and re.fullmatch('[a-f0-9]{32}', import_id)
                and not (root / import_id / 'job.json').exists()):
            _reclaim(runtime, project, import_id)


def _reclaim(runtime, project, import_id):
    with native_graphics_writer(runtime.project_graphics.work) as writer:
        while True:
            with writer(write=True) as work:
                pending = []
                size = 0
                for identity, digest, length in work.connection.execute(
                    '''SELECT id,sha256,size FROM project_graphic_blobs WHERE project_id=?
                       AND id NOT IN (SELECT blob_id FROM project_graphic_versions
                                      WHERE project_id=? AND blob_id IS NOT NULL)''', (project, project)):
                    if identity != _identity(project, import_id, digest):
                        continue
                    if size + length > capacity.PUBLISH_BATCH_BYTES or len(pending) >= 256:
                        break
                    size += length
                    pending.append((project, identity))
                if not pending:
                    return
                work.connection.executemany(
                    'DELETE FROM project_graphic_blobs WHERE project_id=? AND id=?', pending)
                work.commit()


class Preload:
    def __init__(self, runtime, job, guard):
        self.runtime, self.job, self.guard = runtime, job, guard
        self.lock = Lock()
        self.seen = set()
        self.validated = {}
        self.pending = []
        self.queue = Queue(2)
        self.bytes = self.count = self.logical = 0
        self.error = None

    def _send(self, batch):
        while self.error is None:
            try:
                self.queue.put(batch, timeout=.2)
                return
            except Full:
                self.guard()
        raise self.error

    def _flush(self):
        if self.pending:
            self._send((self.pending, self.bytes, self.count, self.logical))
            self.pending = []
            self.bytes = 0

    def accept(self, data, digest):
        if not 0 < len(data) <= MAX_FILE_BYTES:
            raise GameAssetError('too_large', 'Graphic exceeds the file byte limit')
        with self.lock:
            self.count += 1
            self.logical += len(data)
            if digest in self.seen:
                return
            self.seen.add(digest)
        mime, width, height = validate_upload(data, _native=True, _graphic=True)
        if mime != 'image/png':
            raise GameAssetError('image', 'Native frame is not PNG')
        with self.lock:
            self.validated[digest, mime, len(data)] = (width, height)
            if self.bytes + len(data) > capacity.PUBLISH_BATCH_BYTES or len(self.pending) >= 256:
                self._flush()
            self.pending.append((_identity(self.job['project']['id'], self.job['import_id'], digest), self.job['project']['id'],
                                 digest, mime, len(data), width, height, data))
            self.bytes += len(data)

    def _write(self):
        try:
            project = self.job['project']['id']
            service = self.runtime.project_graphics
            actor = Actor(self.job['actor_id'])
            with native_graphics_writer(service.work) as writer:
                while (batch := self.queue.get()) is not None:
                    rows, size, count, logical = batch
                    self.guard()
                    with writer(write=True) as work:
                        current = ProjectsService._project(work.projects, actor.user_id, project, admin=True)
                        validate_project_context(self.job, current)
                        service.authorize_in_work(work, actor, project, 'edit')
                        work.graphics.require_capacity(project, count, logical)
                        existing = dict(work.connection.execute(
                            'SELECT sha256,size FROM project_graphic_blobs WHERE project_id=? AND sha256 IN ('
                            + ','.join('?' for _ in rows) + ')', (project, *(row[2] for row in rows))))
                        if any(row[2] in existing and row[4] != existing[row[2]] for row in rows):
                            raise GameAssetError('lineage', 'Native PNG size conflicts with a stored digest')
                        size -= sum(existing.values())
                        work.graphics.capacity.require_global(size, MAX_GLOBAL_BYTES)
                        capacity.require_disk(self.runtime.paths.database, size, len(rows), batch=True)
                        work.connection.executemany(
                            '''INSERT INTO project_graphic_blobs(id,project_id,sha256,mime,size,width,height,content)
                               VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(project_id,sha256) DO NOTHING''', rows)
                        work.commit()
                    del rows, batch
        except BaseException as error:
            self.error = error

    @contextmanager
    def collecting(self):
        worker = Thread(target=self._write, name='native-blob')
        worker.start()
        try:
            yield self.accept
            self._flush()
        finally:
            # Even cancellation must wake an idle writer. Never leave writes
            # running when cleanup, preflight or a retry inspects the project.
            while worker.is_alive():
                try:
                    self.queue.put(None, timeout=.2)
                    break
                except Full:
                    pass
            worker.join()
        if self.error is not None:
            raise self.error
