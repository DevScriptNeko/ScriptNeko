"""Application inventory with metadata-only Windows handles.

The standalone patcher ships a frozen copy of paths.py. Keep its file
access and source manifest intact. Only the application's inventory should
list unrelated files held open by a game without requesting file data.
"""
import os
import unicodedata

from . import paths
from .paths import GameLibraryPathError


class _FileAttributes(paths._WindowsIO):
    # FILE_READ_ATTRIBUTES. Only used for a non-directory leaf. child()
    # adds SYNCHRONIZE and validates the handle and the expected file type.
    READ = 0x80


def list_relative_files(root, *, max_files=250000, max_depth=32, check=None):
    """Enumerate pinned directories under the same limits as paths."""
    if os.name != 'nt':
        return paths.list_relative_files(root, max_files=max_files, max_depth=max_depth, check=check)
    if (type(max_files) is not int or not 1 <= max_files <= 250000
            or type(max_depth) is not int or not 0 <= max_depth <= 64):
        raise GameLibraryPathError('invalid_limits')
    files = _FileAttributes()
    directories = paths._win()
    result, seen = [], set()

    def walk(parent, prefix, depth):
        if check:
            check()
        for name, directory in directories.entries(parent):
            if check:
                check()
            if len(seen) >= max_files * 2 + max_depth + 1:
                raise GameLibraryPathError('file_count_limit')
            paths._component(name)
            path = f'{prefix}/{name}' if prefix else name
            if len(path) > 4096:
                raise GameLibraryPathError('path_depth')
            key = unicodedata.normalize('NFC', path).casefold()
            if key in seen:
                raise GameLibraryPathError('duplicate_path')
            seen.add(key)
            if directory:
                if depth >= max_depth:
                    raise GameLibraryPathError('path_depth')
                child = directories.child(parent, name, True)
                try:
                    walk(child, path, depth + 1)
                finally:
                    directories.close(child)
            else:
                if len(result) >= max_files:
                    raise GameLibraryPathError('file_count_limit')
                # Keep the second handle check against a replaced directory entry.
                files.close(files.child(parent, name, False))
                result.append(path)

    with paths._anchor(root) as handle:
        walk(handle, '', 0)
    return tuple(sorted(result))
