"""Reconcile creation evidence only in an unpublished, verified data copy."""
from functools import partial
import json

from scriptneko.adapters.format_files import atomic_write
from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork
from scriptneko.adapters.project_creations import ProjectCreations
from scriptneko.adapters.project_import_recovery import inventory
from scriptneko.adapters.project_retirements import ProjectRetirements, directory_identity
from scriptneko.paths import within


def normalize(source, destination):
    directory = within(source, 'project-creations')
    if not directory.exists():
        return
    work = partial(ProjectsUnitOfWork, destination / 'translator.db')
    original = ProjectCreations(source / 'projects', work, lambda *args: None)
    copied = ProjectCreations(destination / 'projects', work, lambda *args: None)
    for container in sorted(directory.iterdir()):
        record = original.read(container)
        if record is None:
            continue  # Unknown staging is preserved and confers no ownership.
        copy_container = within(copied.directory, container.name)
        if copied.read(copy_container) != record or directory_identity(container) != record['container_id']:
            raise ValueError('Project creation evidence changed during data copy')
        state = copied.state(record['project_id'])
        if state is not None and state['folder'] != record['folder']:
            raise ValueError('Creation identity differs from copied catalog')
        staged, target = within(container, 'files'), within(source / 'projects', record['folder'])
        owned = staged if staged.exists() else target if target.exists() else None
        updated = record | {'container_id': directory_identity(copy_container)}
        if state is None or not state['retired']:
            new_owned = None
            if owned is None and state is not None:
                # Retirement normalization precedes creation normalization. A
                # pending retirement may have quarantined a committed create
                # whose cleanup was deferred. Follow both durable identities,
                # never infer ownership from the copied folder's name.
                retirements = ProjectRetirements(source / 'projects', work, lambda *args: None)
                retirement = retirements.read(record['project_id'])
                if retirement is not None:
                    if (retirement['folder'] != record['folder']
                            or retirement['directory_id'] != record['directory_id']):
                        raise ValueError('Creation and retirement ownership differ')
                    _, _, owned = retirements.paths(record['project_id'])
                    new_owned = within(destination / 'projects', record['folder'])
            if owned is not None:
                if directory_identity(owned) != record['directory_id']:
                    raise ValueError('Project creation directory ownership changed')
                if new_owned is None:
                    new_owned = within(destination, owned.relative_to(source).as_posix())
                inventory(new_owned, inventory(owned))
                updated['directory_id'] = directory_identity(new_owned)
        atomic_write(within(copy_container, 'intent.json'), json.dumps(updated, ensure_ascii=False).encode('utf-8'))
        copied.reconcile(copy_container, updated)
