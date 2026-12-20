"""Clear only host-owned active log streams; rotations and job history survive."""
from copy import deepcopy
from threading import RLock
from uuid import uuid4
from scriptneko.services.projects import ProjectError


class ActiveDiagnosticFiles:
    def __init__(self, handlers, closing):
        self.handlers, self.closing = handlers, closing
        self.lock = RLock()
        self.revision = uuid4().hex
        self.receipt = None
        self.actor = None

    def read(self):
        with self.lock:
            return dict(revision=self.revision, scope='active_files',
                        files=['api', 'errors'], rotations_preserved=True,
                        history_preserved=True, available=not self.closing() and set(self.handlers()) == {'api', 'errors'})

    def clear(self, revision, operation_id, actor_id):
        with self.lock:
            if self.receipt and self.receipt['previous_revision'] == revision and self.receipt['operation_id'] == operation_id and self.actor == actor_id:
                return deepcopy(self.receipt) | {'replayed': True}
            if revision != self.revision:
                raise ProjectError('conflict', 'Diagnostic state changed; reload before a new command')
            handlers = self.handlers()
            if self.closing() or set(handlers) != {'api', 'errors'}:
                raise ProjectError('unavailable', 'Active diagnostic files unavailable')
            # Acquire both logging locks in a fixed order; emit/rollover use them too.
            locked = []
            try:
                for name in ('api', 'errors'):
                    handler = handlers[name]
                    handler.acquire()
                    locked.append(handler)
                results = []
                for name in ('api', 'errors'):
                    try:
                        stream = handlers[name].stream
                        if stream is None or stream.closed:
                            raise OSError('Closed stream')
                        stream.flush()
                        stream.seek(0)
                        stream.truncate()
                        stream.flush()
                        outcome = 'cleared'
                    except Exception:
                        # Files are not a transaction. Record partial outcome, never retry silently.
                        outcome = 'failed'
                    results.append(dict(name=name, state=outcome))
                self.revision = uuid4().hex
                self.actor = actor_id
                self.receipt = dict(success=True, outcome='cleared' if all(r['state'] == 'cleared' for r in results) else 'partial',
                                    revision=self.revision, previous_revision=revision,
                                    operation_id=operation_id, replayed=False, files=results)
                return deepcopy(self.receipt)
            finally:
                for handler in reversed(locked):
                    handler.release()
