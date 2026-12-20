"""Bounded Windows publication delay; never a retry of a business command.

Fresh startup files can briefly reject replace with WinError 5. Sharing handles
also prevent directory rename. Only prepared bytes/the same directory identity
are retried, and a new destination is never merged or replaced.
"""
import logging
import os
from pathlib import Path
import time

logger = logging.getLogger(__name__)
DELAYS = (0.01, 0.03, 0.07, 0.15)


def _publish(operation, apply):
    for attempt in range(len(DELAYS) + 1):
        try:
            return apply()
        except OSError as error:
            winerror = getattr(error, 'winerror', None)
            if os.name != 'nt' or winerror not in (5, 32, 33) or attempt == len(DELAYS):
                raise
            # No exception message, paths, configuration or content in logs.
            logger.warning('Storage publication delayed: operation=%s winerror=%s attempt=%s',
                           operation, winerror, attempt + 1)
            time.sleep(DELAYS[attempt])


def replace_file(source, destination):
    source = Path(source)
    before = source.stat()
    identity = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)

    def apply():
        now = source.stat()
        if source.is_symlink() or not source.is_file() or identity != (
                now.st_dev, now.st_ino, now.st_size, now.st_mtime_ns):
            raise ValueError('Prepared publication file changed')
        return os.replace(source, destination)

    return _publish('replace-file', apply)


def rename_new_directory(source, destination):
    source, destination = Path(source), Path(destination)
    before = source.stat()
    identity = (before.st_dev, before.st_ino)

    def apply():
        if destination.exists() or destination.is_symlink() or destination.is_junction():
            raise FileExistsError('Publication destination appeared; no merge performed')
        now = source.stat()
        if (not source.is_dir() or source.is_symlink() or source.is_junction()
                or identity != (now.st_dev, now.st_ino)):
            raise ValueError('Prepared publication directory changed')
        return source.rename(destination)

    return _publish('rename-new-directory', apply)
