"""Project notes share the existing metadata repository and write transaction."""

from .projects import ProjectsUnitOfWork
from .edits import EditsRepository


class ProjectInfoWork(ProjectsUnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.access = EditsRepository(self.connection)
        return self
