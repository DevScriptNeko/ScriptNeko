"""Graphic storage accounting within one caller-owned write transaction.

The SQLite writer boundary keeps this snapshot stable against other writers.
Only successful blob/version inserts advance it; work lifecycle and savepoint
boundaries invalidate it. Ordinary reads retain authoritative SQL projections.
"""
from scriptneko.services.edits import EditError
from scriptneko.services import graphic_limits


class GraphicCapacity:
    def __init__(self, connection, work=None, project_byte_limit=None):
        self.connection, self.work = connection, work
        self.project_byte_limit = project_byte_limit
        self.invalidate()

    @property
    def max_project_bytes(self):
        return graphic_limits.MAX_PROJECT_BYTES if self.project_byte_limit is None else self.project_byte_limit

    def invalidate(self):
        self.projects = {}
        self.global_bytes = None

    def _active(self):
        active = (self.work is not None and self.work.write
                  and self.work.connection is self.connection
                  and self.connection.in_transaction)
        if not active:
            self.invalidate()
        return active

    def require_project(self, project_id, files, size):
        active = self._active()
        current = self.projects.get(project_id) if active else None
        if current is None:
            current = tuple(graphic_limits.usage(self.connection, project_id))
            if active:
                self.projects[project_id] = current
        count, stored = current
        if count + files > graphic_limits.MAX_PROJECT_FILES or stored + size > self.max_project_bytes:
            raise EditError('too_large', 'Project graphic storage capacity exceeded')

    def require_global(self, size, maximum):
        active = self._active()
        stored = self.global_bytes if active else None
        if stored is None:
            stored = self.connection.execute('SELECT COALESCE(sum(size),0) FROM project_graphic_blobs').fetchone()[0]
            if active:
                self.global_bytes = stored
        if stored + size > maximum:
            raise EditError('too_large', 'Installation graphics storage capacity exceeded')

    def blob_inserted(self, size):
        if self._active() and self.global_bytes is not None:
            self.global_bytes += size

    def version_inserted(self, project_id, size):
        if self._active() and project_id in self.projects:
            count, stored = self.projects[project_id]
            self.projects[project_id] = count + 1, stored + size
