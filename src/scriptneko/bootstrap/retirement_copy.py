"""Resolve retirement intents only inside an unpublished, verified data copy."""
import json
from functools import partial

from scriptneko.adapters.format_files import atomic_write
from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork
from scriptneko.adapters.project_import_recovery import inventory
from scriptneko.adapters.project_retirements import ProjectRetirements, directory_identity
from scriptneko.paths import within


def normalize(source, destination):
    """Caller holds the source lease; never open or modify its database.

    The copied SQLite snapshot decides restore versus erase. Source inode and
    complete copied inventory must agree before binding ownership in staging.
    Normalizing before backup hashes avoids carrying machine-specific inode
    claims into an archive. Unverifiable evidence aborts publication.
    """
    directory = within(source, 'project-retirements')
    if not directory.exists():
        return
    work = partial(ProjectsUnitOfWork, destination / 'translator.db')
    original = ProjectRetirements(source / 'projects', work, lambda *args: None)
    copied = ProjectRetirements(destination / 'projects', work, lambda *args: None)
    for child in sorted(directory.iterdir()):
        record = original.read(child.name)
        if record is None:
            continue
        if copied.read(child.name) != record:
            raise ValueError('Retirement evidence changed during data copy')
        state = copied.state(child.name)
        if state is None or state['folder'] != record['folder']:
            raise ValueError('Retirement project missing from copied database')
        _, _, quarantine = original.paths(child.name)
        target = quarantine if quarantine.exists() else within(source / 'projects', record['folder'])
        # After a completed erase, a recreated original folder is unrelated.
        if quarantine.exists() or not state['retired']:
            if directory_identity(target) != record['directory_id']:
                raise ValueError('Retirement directory ownership changed')
            new_target = within(destination, target.relative_to(source).as_posix())
            inventory(new_target, inventory(target))
            _, journal, _ = copied.paths(child.name)
            atomic_write(journal, json.dumps(record | {'directory_id': directory_identity(new_target)},
                                             ensure_ascii=False).encode('utf-8'))
        copied.reconcile(child.name, strict=True)
