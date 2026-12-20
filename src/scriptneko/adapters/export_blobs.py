"""Bounded derived blobs; logical export provenance remains in SQLite.

Only new blob-<digest> copies verified against committed provenance may be
evicted. Legacy exports and unknown files are counted but never deleted.
Callers retain detached bytes, not a lease on a historical cache pathname.
The supported installation owns its data lease in one process.
"""
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import stat
from threading import RLock

from scriptneko.formats import FormatError
from scriptneko.paths import within
from .format_files import atomic_write


@dataclass(frozen=True)
class ExportLimits:
    total_bytes: int = 4 * 1024**3
    project_bytes: int = 1024**3
    total_files: int = 20000
    project_files: int = 10000
    document_files: int = 2
    free_bytes: int = 128 * 1024**2

    def __post_init__(self):
        for name in ('total_bytes', 'project_bytes', 'total_files', 'project_files'):
            if type(getattr(self, name)) is not int or getattr(self, name) <= 0:
                raise ValueError('Positive export limits required')
        if type(self.document_files) is not int or self.document_files < 2:
            raise ValueError('Retain at least the current and next export')
        if type(self.free_bytes) is not int or self.free_bytes < 0:
            raise ValueError('Nonnegative free-space reserve required')


_locks = {}
_registry_lock = RLock()
_BLOB = re.compile(r'blob-([a-f0-9]{64})(?:\.[^/\\]+)?\Z')


class ExportBlobs:
    def __init__(self, root, limits=None):
        self.root = Path(root).absolute()
        self.limits = limits or ExportLimits()
        with _registry_lock:
            self.lock = _locks.setdefault(str(self.root.resolve()).casefold(), RLock())

    def _files(self):
        """Count all allocated regular files, including unowned legacy copies."""
        result = []
        if not self.root.exists():
            return result
        def fail(error):
            raise error
        for parent, dirs, names in os.walk(self.root, onerror=fail, followlinks=False):
            for name in dirs:
                path = within(parent, name)
                if not stat.S_ISDIR(path.stat().st_mode):
                    raise FormatError('storage', 'Unsafe export cache directory')
            for name in names:
                path = within(parent, name)
                info = path.stat()
                if not stat.S_ISREG(info.st_mode):
                    raise FormatError('storage', 'Unsafe export cache file')
                relative = path.relative_to(self.root)
                result.append((path, info, relative.parts[0] if len(relative.parts) > 1 else None))
                if len(result) > self.limits.total_files:
                    raise FormatError('storage_limit', 'Export cache file budget exceeded')
        return result

    @staticmethod
    def _verified(path, expected):
        if not stat.S_ISREG(path.stat().st_mode):
            return False
        # A changed special file must not block before fstat can reject it.
        flags = os.O_RDONLY | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_NOFOLLOW', 0)
        with open(path, 'rb', opener=lambda name, ignored: os.open(name, flags)) as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_size > 64 * 1024**2:
                return False
            digest, size = sha256(), 0
            while chunk := stream.read(1024 * 1024):
                size += len(chunk)
                if size > 64 * 1024**2:
                    return False
                digest.update(chunk)
            after = path.stat()
        return (size == before.st_size and digest.hexdigest() == expected
                and (before.st_dev, before.st_ino, before.st_mtime_ns, before.st_size)
                == (after.st_dev, after.st_ino, after.st_mtime_ns, after.st_size))

    def store(self, document_id, suffix, content, *, project_documents,
              committed_hashes, current_hash=None, publishing=False):
        """Reserve bounded space under the shared installation cache lock.

        Failed writes leave the caller's outbox unacknowledged. Provenance is
        committed by the caller before another render can enter its boundary.
        No database transaction is held during filesystem I/O.
        """
        if not isinstance(content, bytes) or len(content) > 64 * 1024**2:
            raise FormatError('size', 'Export exceeds the 64 MiB document limit')
        fingerprint = sha256(content).hexdigest()
        with self.lock:
            within(self.root.parent, self.root.name)
            directory = within(self.root, document_id)
            target = within(directory, 'blob-' + fingerprint + suffix)
            if target.exists():
                if not self._verified(target, fingerprint):
                    raise FormatError('storage', 'Export cache content requires review')
                if publishing and shutil.disk_usage(directory).free < len(content) + self.limits.free_bytes:
                    raise FormatError('storage_limit', 'Insufficient space for export')
                os.utime(target, None)
                return target
            files = self._files()
            own = [item for item in files if item[2] == document_id and item[0].parent == directory]
            # Preserve the current projection until its replacement is durable.
            protected = {fingerprint, current_hash}
            candidates = []
            for path, info, _ in own:
                match = _BLOB.fullmatch(path.name)
                if (match and match.group(1) not in protected
                        and match.group(1) in committed_hashes):
                    candidates.append((path, info, match.group(1)))
            candidates.sort(key=lambda item: (item[1].st_mtime_ns, item[0].name))
            managed_count = sum(bool(_BLOB.fullmatch(path.name)) for path, _, _ in own)
            for path, _, expected in candidates:
                if managed_count < self.limits.document_files:
                    break
                if self._verified(path, expected):
                    path.unlink()
                    managed_count -= 1
            if managed_count >= self.limits.document_files:
                raise FormatError('storage_limit', 'Export history needs storage review')
            files = self._files()
            project = [item for item in files if item[2] in project_documents]
            limits = self.limits
            if (sum(info.st_size for _, info, _ in files) + len(content) > limits.total_bytes
                    or sum(info.st_size for _, info, _ in project) + len(content) > limits.project_bytes
                    or len(files) + 1 > limits.total_files
                    or len(project) + 1 > limits.project_files):
                raise FormatError('storage_limit', 'Export cache storage budget exceeded')
            # Account also for the atomic output replacement's temporary file.
            required = len(content) * (2 if publishing else 1) + limits.free_bytes
            allocation_root = self.root if self.root.is_dir() else self.root.parent
            if shutil.disk_usage(allocation_root).free < required:
                raise FormatError('storage_limit', 'Insufficient space for export')
            # A rejected new document must not allocate even an empty directory.
            directory.mkdir(parents=True, exist_ok=True)
            atomic_write(target, content)
            return target
