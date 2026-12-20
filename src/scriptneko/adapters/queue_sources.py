"""Canonical source selection and parser-only preview, without provider access."""

import json
from scriptneko.paths import within
from scriptneko.services.projects import Project, ProjectError
from .translation_jobs import source_digest
from .persistence.projects import DocumentsRepository


class QueueSources:
    def __init__(self, runtime):
        self.runtime = runtime

    def scan(self, project):
        model = Project(project['id'],project['folder'],json.loads(project['metadata']))
        return self.runtime.file_catalog.scan(model)

    def snapshot(self, project, key):
        path = within(self.runtime.paths.projects,project['folder'],key)
        digest = source_digest(path)
        if self.runtime.jobs.latest(project['id'], key):
            return dict(source_hash=digest, completed=False)
        baseline = self.runtime.queue_baselines.read(project['id'], key)
        if not baseline or baseline.get('released'):
            return dict(source_hash=digest, completed=False)
        metadata = Project(project['id'], project['folder'], json.loads(project['metadata'])).public()
        recipe = self.runtime.templates.get_template_for_file(metadata, path)
        with self.runtime.edit_work() as work:
            document_id = DocumentsRepository(work.connection).id_for(project['id'], key)
            entries = {e['unit_id']: e for e in
                       self.runtime.editing.entries_in_work(work, project['id'], document_id)} if document_id else {}
        done = self.runtime.queue_baselines.completed(project['id'], key, digest,
                                                      recipe.recipe if recipe else {}, entries)
        return dict(source_hash=digest, completed=len(done) == baseline['total'])

    def preview(self, project, key, expected):
        path = within(self.runtime.paths.projects,project['folder'],key)
        if source_digest(path) != expected:
            raise ProjectError('conflict','Source changed during queue preparation')
        metadata = Project(project['id'],project['folder'],json.loads(project['metadata'])).public()
        recipe = self.runtime.templates.get_template_for_file(metadata,path)
        if not recipe:
            raise ProjectError('invalid','No assigned recipe supports this file')
        units = recipe.extract_texts(str(path))
        if source_digest(path) != expected:
            raise ProjectError('conflict','Source changed during parsing')
        return len(units)
