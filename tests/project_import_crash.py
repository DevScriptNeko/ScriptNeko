"""Child process fault injection for disposable project-import fixtures only."""
import os
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork
from scriptneko.adapters.project_archives import ProjectArchives, StagedArchive
from scriptneko.services.project_imports import ProjectImports
from scriptneko.bootstrap.context_migration import import_project
from scriptneko.bootstrap.avatar_migration import capture_project


def main():
    database, projects, archive, folder, phase = sys.argv[1:]
    publish, commit = StagedArchive.publish, ProjectsUnitOfWork.commit

    def interrupted_publish(self, name):
        if phase == 'before_publish':
            os._exit(73)
        publish(self, name)
        if phase == 'after_publish':
            os._exit(73)

    def interrupted_commit(self):
        commit(self)
        if phase == 'after_commit':
            os._exit(73)

    def import_assets(work, project, content):
        import_project(work, projects, project, archive=content)
        capture_project(work, project, content, names=[])

    service = ProjectImports(lambda **kw: ProjectsUnitOfWork(database, **kw),
                             ProjectArchives(projects), lambda name: True, lambda: '',
                             import_assets)
    with patch.object(StagedArchive, 'publish', interrupted_publish), \
            patch.object(ProjectsUnitOfWork, 'commit', interrupted_commit), \
            open(archive, 'rb') as stream:
        service.upload(1, {'name': 'Literal <project>', 'folder': folder,
                           'upload_id': 'a' * 32}, stream)
    raise AssertionError('Crash boundary was not reached')


if __name__ == '__main__':
    main()
