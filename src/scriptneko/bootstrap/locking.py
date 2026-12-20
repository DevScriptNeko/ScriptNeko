"""Process-owned data-directory lease, shared by the host and offline tools.

The marker is deliberately never unlinked: deleting a locked file would allow
another process to lock a different inode. The OS releases the lease on exit.
This is a local-filesystem contract, not a distributed/NFS lock.
"""
import os
from pathlib import Path


class DataDirectoryBusy(RuntimeError):
    pass


class DataDirectoryLock:
    def __init__(self, directory):
        self.directory = Path(directory).resolve()
        self._stream = None

    def acquire(self):
        if self._stream is not None:
            raise RuntimeError('Lease already acquired')
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        marker = self.directory / '.scriptneko.lock'
        if marker.is_symlink() or marker.is_junction():
            raise ValueError('Data-directory lock cannot be a link')
        stream = marker.open('a+b')
        try:
            if os.name == 'nt':
                import msvcrt
                if stream.seek(0, 2) == 0:
                    stream.write(b'\0')
                    stream.flush()
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            stream.close()
            raise DataDirectoryBusy('Data directory is in use. Stop its server and maintenance tools first.') from exc
        self._stream = stream
        return self

    def close(self):
        stream, self._stream = self._stream, None
        if stream is not None:
            # Closing the descriptor also unlocks it, including on Windows.
            stream.close()

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *_):
        self.close()
