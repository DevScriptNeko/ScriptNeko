"""Empty-project publication with durable identity evidence and fresh DB recovery.

The data-directory lease excludes other live hosts. The local lock spans the
writer and reconciliation. Only an unchanged, empty directory can be removed;
an exception never proves rollback and no recovery path deletes file contents.
"""
from contextlib import contextmanager
import json
import re
import tempfile
from pathlib import Path
from threading import RLock

from scriptneko.paths import components, within
from scriptneko.services.projects import ProjectError
from .format_files import atomic_write
from .integrity_json import read_evidence
from .project_retirements import directory_identity
from .storage_filesystem import filesystem_name, is_exfat


def conflict():
    return ProjectError('conflict', 'Project creation evidence does not match storage; preserve files and review recovery')


def directory_id(value):
    return (isinstance(value, list) and len(value) == 2
            and all(type(part) is int and part >= 0 for part in value) and value[1] != 0)


class ProjectCreations:
    def __init__(self, root, unit_of_work, report):
        self.root, self.unit_of_work, self.report = root, unit_of_work, report
        self.lock = RLock()

    @property
    def directory(self):
        return within(self.root.parent, 'project-creations')

    def read(self, container):
        container = within(self.directory, container.name)
        journal = within(container, 'intent.json')
        if not journal.exists():
            return None  # Unrecorded staging is preserved, never adopted/deleted.
        if journal.stat().st_size > 16384:
            raise conflict()
        record = read_evidence(journal.read_text(encoding='utf-8'))
        if (not isinstance(record, dict)
                or set(record) != {'version', 'project_id', 'folder', 'container_id', 'directory_id'}
                or type(record['version']) is not int or record['version'] != 1
                or not isinstance(record['project_id'], str) or not re.fullmatch('[a-f0-9]{32}', record['project_id'])
                or not container.name.startswith(record['project_id'] + '-')
                or len(components(record['folder'])) != 1
                or not directory_id(record['container_id']) or not directory_id(record['directory_id'])):
            raise conflict()
        return record

    def state(self, project_id):
        with self.unit_of_work() as work:
            return work.projects.retirement_state(project_id)

    def reconcile(self, container, record=None):
        with self.lock:
            saved = self.read(container)
            if saved is not None:
                if record is not None and saved != record:
                    raise conflict()
                record = saved
            if record is None:
                self.report('Unrecorded project creation staging retained; review recovery')
                return
            # An in-memory record is usable only by its current attempt after a
            # failed journal write. Startup never infers ownership from a name.
            if directory_identity(container) != record['container_id']:
                raise conflict()
            if any(child.name not in {'intent.json', 'files'} for child in container.iterdir()):
                raise conflict()
            state = self.state(record['project_id'])
            staged, target = within(container, 'files'), within(self.root, record['folder'])
            if state is not None:
                if state['folder'] != record['folder'] or staged.exists():
                    raise conflict()
                if not state['retired'] and (not target.exists() or directory_identity(target) != record['directory_id']):
                    raise conflict()
                # A confirmed create (including a later retirement) owns its
                # catalog history. Never erase its storage or new file contents.
            else:
                owned = staged if staged.exists() else target if target.exists() else None
                if owned is not None:
                    if directory_identity(owned) != record['directory_id'] or any(owned.iterdir()):
                        raise conflict()
                    owned.rmdir()  # Empty only; never recursive deletion.
            try:
                # Refuse changed evidence immediately before forgetting it.
                if self.read(container) != saved or directory_identity(container) != record['container_id']:
                    raise conflict()
                within(container, 'intent.json').unlink(missing_ok=True)
                container.rmdir()
            except OSError:
                self.report('Project creation evidence cleanup pending; project ID %s', record['project_id'])
                if state is None:
                    raise

    def recover(self):
        with self.lock:
            if self.directory.exists():
                for container in sorted(self.directory.iterdir()):
                    try:
                        self.reconcile(within(self.directory, container.name))
                    except (OSError, ValueError) as error:
                        raise ProjectError('unavailable', 'Project creation requires storage recovery') from error

    def validate_filesystem(self):
        # This is a known incompatibility, not a claim that unknown filesystems
        # are safe. Recovery's identity checks remain mandatory on every volume.
        if any(is_exfat(filesystem_name(path)) for path in (self.root, self.directory)):
            raise ProjectError('unsupported_filesystem',
                'Project data on exFAT is not supported. Choose NTFS, ext4 or another supported filesystem.')

    @contextmanager
    def operation(self):
        with self.lock:
            # Existing evidence is always reconciled first, independent of
            # whether this volume can admit a new project creation.
            self.recover()
            # Reject known incompatible filesystems before creating a project
            # or its journal; never relax recovery.
            self.validate_filesystem()
            attempt = _Attempt(self)
            try:
                yield attempt
            finally:
                if attempt.record is not None:
                    try:
                        self.reconcile(attempt.container, attempt.record)
                    except OSError as error:
                        raise ProjectError('unavailable', 'Project creation requires storage recovery') from error


class _Attempt:
    def __init__(self, storage):
        self.storage, self.container, self.record = storage, None, None

    def prepare(self, project):
        storage = self.storage
        try:
            target = within(storage.root, project.folder)
            storage.root.mkdir(parents=True, exist_ok=True)
            if storage.root.is_symlink() or storage.root.is_junction():
                raise conflict()
            if any(child.name.casefold() == project.folder.casefold() for child in storage.root.iterdir()):
                raise ProjectError('conflict', 'Project storage name already occupied')
            storage.directory.mkdir(parents=True, exist_ok=True)
            allocated = Path(tempfile.mkdtemp(prefix=project.id + '-', dir=storage.directory))
            self.container = within(storage.directory, allocated.name)
            staged = within(self.container, 'files')
            staged.mkdir()
            self.record = {'version': 1, 'project_id': project.id, 'folder': project.folder,
                           'container_id': directory_identity(self.container), 'directory_id': directory_identity(staged)}
            atomic_write(within(self.container, 'intent.json'), json.dumps(self.record, ensure_ascii=False).encode('utf-8'))
            if target.exists():
                raise ProjectError('conflict', 'Project storage name appeared during creation')
            staged.rename(target)
        except ProjectError:
            raise
        except ValueError as error:
            raise ProjectError('invalid', str(error)) from error
        except OSError as error:
            raise ProjectError('unavailable', 'Project storage unavailable') from error
