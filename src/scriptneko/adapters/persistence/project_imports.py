"""Project and graphics subaggregates share one source-publication transaction."""

from .projects import ProjectsUnitOfWork
from .project_graphics import ProjectGraphicsRepository


class ProjectImportWork(ProjectsUnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.graphics = ProjectGraphicsRepository(self.connection, work=self)
        return self

    def commit(self):
        try:
            return super().commit()
        finally:
            self.graphics.invalidate_capacity()

    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.graphics.invalidate_capacity()
