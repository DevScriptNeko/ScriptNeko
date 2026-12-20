"""Recoverable retirement: quarantine before commit, erase only a DB tombstone.

The host owns the data-directory lease. The local lock spans the transaction
and reconciliation; SQLite serializes other project mutations. No file is
deleted until a fresh read confirms that retirement actually committed.
"""
from contextlib import contextmanager
import json
import re
import shutil
from threading import RLock

from scriptneko.paths import components, within
from scriptneko.services.projects import ProjectError
from .format_files import atomic_write
from .integrity_json import read_evidence
from .storage_filesystem import filesystem_name, is_exfat


def conflict():
    return ProjectError('conflict', 'Project retirement evidence does not match storage; preserve files and review recovery')


def directory_identity(path):
    if not path.is_dir() or path.is_symlink() or path.is_junction():
        raise conflict()
    stat = path.stat()
    if not stat.st_ino:
        raise conflict()
    return [stat.st_dev, stat.st_ino]


class ProjectRetirements:
    def __init__(self, root, unit_of_work, report):
        self.root, self.unit_of_work, self.report = root, unit_of_work, report
        self.lock = RLock()

    def paths(self, project_id):
        if not isinstance(project_id, str) or not re.fullmatch('[a-f0-9]{32}', project_id):
            raise conflict()
        directory = within(self.root.parent, 'project-retirements', project_id)
        return directory, within(directory, 'intent.json'), within(directory, 'files')

    def read(self, project_id):
        directory, journal, _ = self.paths(project_id)
        if directory.exists() and any(child.name not in {'intent.json', 'files'} for child in directory.iterdir()):
            raise conflict()
        if not journal.exists():
            # A crash may happen between mkdir and the atomic journal write.
            # Unrecognized contents must never be treated as owned file data.
            if directory.exists() and any(directory.iterdir()):
                raise conflict()
            return None
        if journal.stat().st_size > 16384:
            raise conflict()
        record = read_evidence(journal.read_text(encoding='utf-8'))
        if not isinstance(record, dict) or set(record) != {'version', 'project_id', 'folder', 'directory_id'} or \
                type(record['version']) is not int or record['version'] != 1 or \
                record['project_id'] != project_id or len(components(record['folder'])) != 1:
            raise conflict()
        identity = record['directory_id']
        if not isinstance(identity, list) or len(identity) != 2 or \
                any(type(value) is not int or value < 0 for value in identity) or not identity[1]:
            raise conflict()
        return record

    def state(self, project_id):
        with self.unit_of_work() as work:
            return work.projects.retirement_state(project_id)

    @contextmanager
    def operation(self, project_id):
        # No storage access before the service authorizes the operation.
        with self.lock:
            self.reconcile(project_id)
            try:
                yield self
            finally:
                # Also handles exceptions raised *after* a successful commit.
                # Never infer a rollback merely from a Python exception.
                self.reconcile(project_id)

    def stage(self, project):
        try:
            if len(components(project.folder)) != 1:
                raise conflict()
            directory, journal, quarantine = self.paths(project.id)
            if self.read(project.id) is not None:
                raise conflict()
            target = within(self.root, project.folder)
            if not target.exists():
                return
            if any(is_exfat(filesystem_name(path)) for path in (target, directory)):
                raise ProjectError('unsupported_filesystem',
                    'Project data on exFAT is not supported. Choose NTFS, ext4 or another supported filesystem.')
            record = {'version': 1, 'project_id': project.id, 'folder': project.folder,
                      'directory_id': directory_identity(target)}
            directory.mkdir(parents=True, exist_ok=True)
            atomic_write(journal, json.dumps(record, ensure_ascii=False).encode('utf-8'))
            target.rename(quarantine)
        except ProjectError:
            raise
        except ValueError as exc:
            raise conflict() from exc
        except OSError as exc:
            raise ProjectError('unavailable', 'Could not stage project files; retirement was not committed') from exc

    def _recover(self, project_id, record, state):
        directory, journal, quarantine = self.paths(project_id)
        if state is None or state['folder'] != record['folder']:
            raise conflict()
        target = within(self.root, record['folder'])
        if not state['retired']:
            if quarantine.exists():
                if target.exists() or directory_identity(quarantine) != record['directory_id']:
                    raise conflict()
                quarantine.rename(target)
            elif not target.exists() or directory_identity(target) != record['directory_id']:
                raise conflict()
        elif quarantine.exists():
            if directory_identity(quarantine) != record['directory_id']:
                raise conflict()
            # Reject nested junctions/symlinks before recursive deletion. The
            # original folder may now contain unrelated files: never touch it.
            pending = [quarantine]
            while pending:
                for child in pending.pop().iterdir():
                    child = within(quarantine, child.relative_to(quarantine).as_posix())
                    if child.is_dir():
                        pending.append(child)
            shutil.rmtree(quarantine)
        journal.unlink()
        directory.rmdir()

    def reconcile(self, project_id, *, strict=False):
        with self.lock:
            state = None
            try:
                record = self.read(project_id)
                if record is None:
                    return
                state = self.state(project_id)
                self._recover(project_id, record, state)
            except Exception:
                # A committed retirement is already complete from the caller's
                # perspective. Leave its journal for cleanup at the next start.
                self.report('Project retirement recovery pending; project ID %s', project_id)
                if strict or state is None or not state['retired']:
                    raise ProjectError('unavailable', 'Project retirement requires storage recovery') from None

    def recover(self):
        directory = within(self.root.parent, 'project-retirements')
        if directory.exists():
            for child in sorted(directory.iterdir()):
                self.reconcile(child.name)
