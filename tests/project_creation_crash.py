"""Own synthetic project writer killed at real publication/commit boundaries."""
from functools import partial
import os
from pathlib import Path
import sys
from unittest.mock import patch

from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork
from scriptneko.adapters.project_creations import ProjectCreations
from scriptneko.services.projects import ProjectsService
import scriptneko.adapters.project_creations as creation

database, projects, phase = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
work = partial(ProjectsUnitOfWork, database)
storage = ProjectCreations(projects, work, lambda *args: None)
service = ProjectsService(work, storage)
write, rename, commit, unlink = creation.atomic_write, Path.rename, ProjectsUnitOfWork.commit, Path.unlink


def journal(path, content):
    if phase == 'before_journal':
        os._exit(73)
    write(path, content)
    if phase == 'after_journal':
        os._exit(73)


def publish(path, target):
    if path.name == 'files' and phase == 'before_publish':
        os._exit(73)
    result = rename(path, target)
    if path.name == 'files' and phase == 'after_publish':
        os._exit(73)
    return result


def publish_catalog(unit):
    if phase == 'before_commit':
        os._exit(73)
    commit(unit)
    if phase == 'after_commit':
        os._exit(73)


def forget(path, *args, **kwargs):
    if path.name == 'intent.json' and phase == 'before_forget':
        os._exit(73)
    return unlink(path, *args, **kwargs)


with patch.object(creation, 'atomic_write', journal), patch.object(Path, 'rename', publish), \
     patch.object(ProjectsUnitOfWork, 'commit', publish_catalog), patch.object(Path, 'unlink', forget):
    service.create(1, {'name': 'Crash fixture', 'folder': 'Crash'})
raise RuntimeError('Crash boundary was not reached')
