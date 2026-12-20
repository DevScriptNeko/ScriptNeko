"""Bounded filesystem samples. Never parse a game file or follow a linked path."""
import os
import stat
from pathlib import Path
from scriptneko.paths import components, within
from scriptneko.languages import is_project_metadata
from scriptneko.services.projects import ProjectError
from scriptneko.services.recipe_samples import MAX_SAMPLE_BYTES

MAX_ENTRIES = 10000
MAX_BYTES = MAX_SAMPLE_BYTES
MAX_DEPTH = 32
EXTENSIONS = {'.json', '.xml', '.xliff', '.csv', '.txt', '.sc', '.xlsx', '.xls', '.ods'}
SKIP_DIRS = {'.git', '.svn', '__pycache__'}


def sample_key(key):
    if not isinstance(key, str) or '\\' in key or len(key) > 2048:
        raise ProjectError('invalid', 'Invalid sample key')
    try:
        parts = components(key)
    except ValueError as error:
        raise ProjectError('invalid', 'Invalid sample key') from error
    if (len(parts) > MAX_DEPTH or any(p.startswith('.') or p in SKIP_DIRS for p in parts)
            or is_project_metadata(parts[-1]) or Path(parts[-1]).suffix.lower() not in EXTENSIONS):
        raise ProjectError('invalid', 'Unsupported sample file')
    return parts


class RecipeSourceStorage:
    def __init__(self, root):
        self.root = root

    @staticmethod
    def _path(root, *parts):
        try:
            return within(root, *parts)
        except ValueError as error:
            raise ProjectError('invalid', 'Invalid sample path') from error

    def files(self, folder):
        root = self._path(self.root, folder)
        pending, result, visited = [(root, 0)], [], 0
        try:
            while pending:
                directory, depth = pending.pop()
                directory = self._path(self.root, folder) if directory == root else self._path(root, directory.relative_to(root).as_posix())
                with os.scandir(directory) as entries:
                    for entry in entries:
                        visited += 1
                        if visited > MAX_ENTRIES:
                            raise ProjectError('too_large', 'Project exceeds sample listing limit')
                        if entry.name.startswith('.') or entry.name in SKIP_DIRS or entry.is_symlink() or Path(entry.path).is_junction():
                            continue
                        path = self._path(root, Path(entry.path).relative_to(root).as_posix())
                        if entry.is_dir(follow_symlinks=False):
                            if depth + 1 >= MAX_DEPTH:
                                raise ProjectError('too_large', 'Project exceeds sample depth limit')
                            pending.append((path, depth + 1))
                        elif entry.is_file(follow_symlinks=False) and path.suffix.lower() in EXTENSIONS and not is_project_metadata(entry.name):
                            key = path.relative_to(root).as_posix()
                            if len(key) > 2048:
                                raise ProjectError('too_large', 'Sample key exceeds listing limit')
                            result.append(key)
        except FileNotFoundError as error:
            raise ProjectError('not_found', 'Sample directory no longer exists') from error
        except OSError as error:
            raise ProjectError('unavailable', 'Sample storage unavailable') from error
        return sorted(result)

    def read(self, folder, key):
        sample_key(key)
        path = self._path(self.root, folder, key)
        try:
            if not stat.S_ISREG(path.stat().st_mode):
                raise ProjectError('invalid', 'Expected a regular sample file')
            with path.open('rb') as stream:
                before = os.fstat(stream.fileno())
                if not stat.S_ISREG(before.st_mode):
                    raise ProjectError('invalid', 'Expected a regular sample file')
                if before.st_size > MAX_BYTES:
                    raise ProjectError('too_large', 'Sample exceeds 8 MiB')
                raw = stream.read(MAX_BYTES + 1)
                after = os.fstat(stream.fileno())
            current = self._path(self.root, folder, key).stat()
            # Windows fstat/path stat disagree on ctime semantics; compare identity, size and mtime.
            if any((s.st_ino, s.st_dev, s.st_size, s.st_mtime_ns) !=
                   (before.st_ino, before.st_dev, before.st_size, before.st_mtime_ns)
                   for s in (after, current)):
                raise ProjectError('conflict', 'Sample changed during read; retry')
            if len(raw) > MAX_BYTES:
                raise ProjectError('too_large', 'Sample exceeds 8 MiB')
            return raw
        except FileNotFoundError as error:
            raise ProjectError('not_found', 'Sample file not found') from error
        except OSError as error:
            raise ProjectError('unavailable', 'Sample storage unavailable') from error

    def folders(self):
        # Include unmanaged names and links as occupied, without following them.
        result = []
        try:
            with os.scandir(self.root) as entries:
                for entry in entries:
                    if len(result) >= MAX_ENTRIES:
                        raise ProjectError('too_large', 'Storage exceeds folder listing limit')
                    result.append(entry.name)
        except OSError as error:
            raise ProjectError('unavailable', 'Project storage unavailable') from error
        return sorted(result)
