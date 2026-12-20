"""One read snapshot for a local device's credential and project membership."""
from .sqlite import UnitOfWork
from .self_account import CredentialsRepository
from .projects import ProjectsRepository


class DeviceCredentialsWork(UnitOfWork):
    def __enter__(self):
        super().__enter__()
        self.credentials = CredentialsRepository(self.connection)
        self.projects = ProjectsRepository(self.connection)
        return self
