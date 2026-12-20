"""Hard process exits against disposable retirement fixtures, never a server."""
import os
from pathlib import Path
import sys
import shutil
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork
from scriptneko.adapters.project_retirements import ProjectRetirements
from scriptneko.services.projects import ProjectsService


def main():
    database, projects, project_id, phase = sys.argv[1:]
    work = lambda **kw: ProjectsUnitOfWork(database, **kw)
    storage = ProjectRetirements(Path(projects), work, lambda *args: None)
    commit = ProjectsUnitOfWork.commit
    rename, erase = Path.rename, shutil.rmtree

    def interrupted_rename(self, destination):
        if phase == 'before_move' and Path(destination).name == 'files':
            os._exit(73)
        return rename(self, destination)

    def interrupted_erase(path, *args, **kwargs):
        if phase == 'during_erase':
            next(Path(path).glob('*.json')).unlink()
            os._exit(73)
        result = erase(path, *args, **kwargs)
        if phase == 'after_erase':
            os._exit(73)
        return result

    def interrupted_commit(self):
        if phase == 'before_commit':
            os._exit(73)
        commit(self)
        if phase == 'after_commit':
            os._exit(73)

    with patch.object(ProjectsUnitOfWork, 'commit', interrupted_commit), \
            patch.object(Path, 'rename', interrupted_rename), \
            patch('shutil.rmtree', interrupted_erase):
        ProjectsService(work, retirement_storage=storage).retire(
            1, project_id, delete_folder=True)
    raise AssertionError('Crash boundary was not reached')


if __name__ == '__main__':
    main()
