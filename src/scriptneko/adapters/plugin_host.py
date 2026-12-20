"""Capability façade over application services, reauthorizing every operation."""
from functools import wraps
from scriptneko.sdk import DocumentChange, PluginError
from scriptneko.sdk._scope import current
from scriptneko.services.edits import Actor, Edit, EditError
from scriptneko.services.projects import ProjectError
from scriptneko.services.jobs import JobError
from .persistence.edits import ENTRY_SELECT
from .plugin_views import entry_view


def errors(function):
    @wraps(function)
    def call(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except (EditError, ProjectError, JobError) as exc:
            error = PluginError(str(exc), code=exc.code)
            error.current = getattr(exc, "current", None)
            if isinstance(error.current, dict):
                error.current = entry_view(error.current)
            raise error from None
    return call


def page(limit, offset):
    if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or not 0 <= offset <= 2147483647:
        raise PluginError("limit must be 1–100; offset must be nonnegative", code="input")


class PluginHost:
    def __init__(self, runtime, plugin_id, grants, state):
        self._runtime, self._plugin_id = runtime, plugin_id
        self._grants, self._state = frozenset(grants), state
        self.documents = Documents(self)
        self.jobs = Jobs(self)
        self.storage = Storage(self)
        self.formats = Formats(self)
        self.enrichment = Enrichment(self)

    @property
    def invocation(self):
        scope = current.get()
        if scope is None:
            raise PluginError("Host services require an active callback", code="context")
        return scope

    def guard(self, capability, *, write=False):
        if capability not in self._grants:
            raise PluginError("Host service not declared: " + capability, code="capability")
        scope = self.invocation
        scope.cancellation.check()
        if write and (scope.readonly or scope.surface != "action"):
            raise PluginError("Writes require a plugin action", code="context")
        return scope

    def project(self, scope, *, admin=False):
        if not scope.project_id:
            raise PluginError("Project callback required", code="context")
        with self._runtime.project_work() as work:
            return self._runtime.projects._project(work.projects, scope.actor_id, scope.project_id, admin=admin)


class Documents:
    def __init__(self, host):
        self.host = host

    @errors
    def list(self, *, limit=50, offset=0):
        page(limit, offset)
        project = self.host.project(self.host.guard("documents.read"))
        with self.host._runtime.edit_work() as work:
            args = (project.id,)
            total = work.connection.execute("SELECT COUNT(*) FROM documents WHERE project_id=?", args).fetchone()[0]
            rows = work.connection.execute("SELECT id,file_key FROM documents WHERE project_id=? ORDER BY file_key,id LIMIT ? OFFSET ?", (*args, limit, offset))
            return {"items": [dict(r) for r in rows], "total": total, "limit": limit, "offset": offset}

    @errors
    def entries(self, document_id, *, limit=100, offset=0):
        page(limit, offset)
        project = self.host.project(self.host.guard("documents.read"))
        with self.host._runtime.edit_work() as work:
            document = work.connection.execute("SELECT id FROM documents WHERE id=? AND project_id=?", (document_id, project.id)).fetchone()
            if not document:
                raise PluginError("Document not found", code="not_found")
            rows = work.connection.execute(ENTRY_SELECT + " AND d.id=? ORDER BY e.id LIMIT ? OFFSET ?", (document_id, limit, offset))
            # Public projection excludes private persistence and location columns.
            items = [entry_view(row) for row in rows]
            return {"items": items, "limit": limit, "offset": offset}

    @errors
    def apply(self, changes, operation_id):
        scope = self.host.guard("documents.write", write=True)
        project = self.host.project(scope)
        if not isinstance(changes, (list, tuple)) or any(not isinstance(c, DocumentChange) for c in changes):
            raise PluginError("Supply DocumentChange objects", code="input")
        edits = [Edit(project.id, c.document_id, c.entry_id, c.expected_revision, c.changes) for c in changes]
        result = self.host._runtime.edits.apply(Actor(user_id=scope.actor_id), edits, operation_id, surface="editor")
        return result | {'entries': [entry_view(entry) for entry in result['entries']]}


class Jobs:
    def __init__(self, host):
        self.host = host

    @staticmethod
    def public(row):
        return {key: value for key, value in row.items() if key != 'folder'}

    @errors
    def list(self):
        project = self.host.project(self.host.guard("jobs.read"), admin=True)
        return [self.public(row) for row in self.host._runtime.jobs.list(project_ids=(project.id,))]

    @errors
    def get(self, job_id):
        project = self.host.project(self.host.guard("jobs.read"), admin=True)
        row = self.host._runtime.jobs.get(job_id)
        if row['project_id'] != project.id:
            raise PluginError("Job not found", code="not_found")
        return self.public(row)

    @errors
    def control(self, job_id, action, *, confirm_retry=False):
        scope = self.host.guard("jobs.control", write=True)
        project = self.host.project(scope, admin=True)
        row = self.host._runtime.jobs.get(job_id)
        if row['project_id'] != project.id:
            raise PluginError("Job not found", code="not_found")
        if type(confirm_retry) is not bool:
            raise PluginError("confirm_retry must be boolean", code="input")
        return self.public(self.host._runtime.jobs.control(job_id, scope.actor_id, action, confirm_retry=confirm_retry))


class Storage:
    def __init__(self, host):
        self.host = host

    def _scope(self, write=False):
        scope = self.host.guard("storage")
        # Observers may maintain their own delivery state, but validators may not.
        if write and scope.readonly:
            raise PluginError("Storage is read-only in this callback", code="context")
        if scope.project_id:
            return "project:" + self.host.project(scope).id
        with self.host._runtime.project_work() as work:
            self.host._runtime.projects._actor(work.projects, scope.actor_id, admin=True)
        return "installation"

    @errors
    def read(self):
        return self.host._state.transact(self._scope())

    @errors
    def update(self, transform):
        return self.host._state.transact(self._scope(write=True), transform)


class Formats:
    def __init__(self, host):
        self.host = host

    def parse(self, format_id, raw, config):
        self.host.guard("formats")
        return self.host._runtime.templates.registry.parse(format_id, raw, config)

    def render(self, document, translations, config):
        self.host.guard("formats")
        return self.host._runtime.templates.registry.render(document, translations, config)


class Enrichment:
    """Generic import service. Actor, project and plugin scope come from the host."""
    def __init__(self, host):
        self.host = host

    @errors
    def read(self):
        scope = self.host.guard("project.read")
        project = self.host.project(scope, admin=True)
        return self.host._runtime.project_enrichment.read(Actor(user_id=scope.actor_id), project.id)

    @errors
    def image_thumbnail(self, data, profile='portrait'):
        scope = self.host.guard('enrichment.prepare', write=True)
        if not isinstance(profile, str) or profile not in {'portrait', 'cover'}:
            raise PluginError('Use the portrait or cover thumbnail profile', code='input')
        if not isinstance(data, bytes) or not data:
            raise PluginError('Image thumbnail requires original image bytes', code='input')
        if len(data) > 5 * 1024 * 1024:
            raise EditError('too_large', 'Image exceeds 5 MiB')

        def authorize():
            with self.host._runtime.project_work() as work:
                if scope.project_id is None:
                    self.host._runtime.projects._actor(work.projects, scope.actor_id, admin=True)
                else:
                    self.host._runtime.projects._project(work.projects, scope.actor_id, scope.project_id, admin=True)

        # A new-project catalogue preview has no project yet. It is still bound
        # to an active administrator's action, never a global background hook.
        authorize()
        content, mime, digest = self.host._runtime.image_derivatives.thumbnail(data, profile)
        scope.cancellation.check()
        authorize()
        return dict(data=content, mime=mime, sha256=digest)

    @errors
    def preview(self, proposal):
        scope = self.host.guard("enrichment.prepare", write=True)
        project = self.host.project(scope, admin=True)
        return self.host._runtime.project_enrichment.preview(
            Actor(user_id=scope.actor_id), project.id, self.host._plugin_id, proposal)

    @errors
    def apply(self, preview_id, operation_id):
        scope = self.host.guard("enrichment.apply", write=True)
        project = self.host.project(scope, admin=True)
        return self.host._runtime.project_enrichment.apply(
            Actor(user_id=scope.actor_id), project.id, self.host._plugin_id, preview_id, operation_id)
