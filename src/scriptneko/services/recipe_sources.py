"""Read-only recipe samples, independent of assigned recipes and imported units."""
import re
from typing import Protocol
from .projects import ProjectsService, ProjectError

from .recipe_samples import decode_sample, ENCODINGS, BINARY_SAMPLE_FORMATS


class SampleStorage(Protocol):
    def files(self, folder: str) -> list[str]: ...
    def read(self, folder: str, key: str) -> bytes: ...
    def folders(self) -> list[str]: ...


class RecipeSources:
    def __init__(self, work, storage: SampleStorage):
        self.work, self.storage = work, storage

    def project(self, actor_id, project_id):
        if not isinstance(project_id, str) or not re.fullmatch('[a-f0-9]{32}', project_id):
            raise ProjectError('invalid', 'Expected a project ID')
        with self.work() as work:
            return ProjectsService._project(work.projects, actor_id, project_id)

    def files(self, actor_id, project_id):
        project = self.project(actor_id, project_id)
        files = self.storage.files(project.folder)
        self.project(actor_id, project_id)
        return dict(project_id=project_id, files=files)

    def read(self, actor_id, project_id, key, encoding='utf-8'):
        project = self.project(actor_id, project_id)
        if not isinstance(encoding, str) or encoding not in ENCODINGS:
            raise ProjectError('invalid', 'Unsupported text encoding')
        raw = self.storage.read(project.folder, key)
        suffix = key.rsplit('.', 1)[-1].lower()
        result = decode_sample(raw, encoding, suffix if suffix in BINARY_SAMPLE_FORMATS else None)
        self.project(actor_id, project_id)
        return dict(project_id=project_id, source_key=key, **result)

    def folders(self, actor_id):
        with self.work() as work:
            ProjectsService._actor(work.projects, actor_id, admin=True)
        folders = self.storage.folders()
        with self.work() as work:
            ProjectsService._actor(work.projects, actor_id, admin=True)
        return dict(folders=folders)
