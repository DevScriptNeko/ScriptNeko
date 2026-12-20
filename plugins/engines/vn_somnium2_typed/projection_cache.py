# SPDX-License-Identifier: GPL-3.0-only
"""One bounded primitive projection entry; callers retain no cached SDK objects."""
from collections.abc import Mapping
from sys import getsizeof
from threading import Lock
from scriptneko.sdk import (
    GameAssetError, native_context_from_dict, native_context_to_dict,
)

LIMIT = 32 * 1024**2
OVERHEAD = 256


def inputs(sources, config, context, maximum=1024):
    """Capture caller mappings once, and revalidate even a forged context."""
    if not isinstance(sources, Mapping) or not isinstance(config, Mapping):
        raise GameAssetError('sources', 'Native projection requires bounded source/config mappings')
    files, options = {}, {}
    for name, stream in sources.items():
        if type(name) is not str or len(name) > 512 or name in files or len(files) >= maximum:
            raise GameAssetError('sources', 'Native projection source names exceed their exact bounds')
        files[name] = stream
    for name, value in config.items():
        if (type(name) is not str or type(value) is not str or len(name) > 64
                or len(value) > 256 or name in options or len(options) >= 2):
            raise GameAssetError('config', 'Native projection config must contain two exact strings')
        options[name] = value
    intent = native_context_from_dict(native_context_to_dict(context))
    return files, options, intent


class PrimitiveProjectionCache:
    __slots__ = ('_entry', '_lock', 'held_bytes', 'max_bytes')

    def __init__(self, max_bytes=LIMIT):
        if type(max_bytes) is not int or not 0 <= max_bytes <= LIMIT:
            raise ValueError('Projection cache budget must stay within 32 MiB')
        self.max_bytes, self.held_bytes = max_bytes, 0
        self._entry, self._lock = None, Lock()

    def get(self, key):
        with self._lock:
            if self._entry is not None and self._entry[0] == key:
                return self._entry[1]
        return None

    def put(self, key, rows):
        entry, pending, weight = (key, rows), [(key, 0), (rows, 0)], OVERHEAD + getsizeof((key, rows))
        valid = True
        while pending:
            value, depth = pending.pop()
            if depth > 16 or type(value) not in (tuple, str, bytes, int, bool, type(None)):
                valid = False
                break
            weight += getsizeof(value)
            if weight > self.max_bytes:
                valid = False
                break
            if type(value) is tuple:
                pending.extend((item, depth + 1) for item in value)
        with self._lock:
            self._entry = entry if valid else None
            self.held_bytes = weight if valid else 0
        return valid
