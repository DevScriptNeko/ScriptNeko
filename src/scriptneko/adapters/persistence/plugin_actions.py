"""One authority snapshot for session credentials and project membership."""
from .self_account import CredentialsUnitOfWork
from .projects import ProjectsRepository


class PluginActionsWork(CredentialsUnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.projects = ProjectsRepository(self.connection)
        return self
