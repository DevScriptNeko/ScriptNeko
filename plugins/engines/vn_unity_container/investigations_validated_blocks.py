# SPDX-License-Identifier: GPL-3.0-only
"""Unwired private optimization for repeatedly read, identical native blocks.

Only successful independent grammar validation is memoized. Source witnesses,
native decompression, exact output length and cancellation remain mandatory.
No pixels, expanded payloads or source streams are retained in this cache.
"""
from collections import OrderedDict
from contextlib import contextmanager
from hashlib import sha256
from threading import Lock, RLock, get_ident

from scriptneko.sdk import GameAssetError
from .lz4_block import decode as strict_decode
from .archive import MAX_INDEX


class ValidatedBlocks:
    MAX_ENTRIES = 131072

    def __init__(self, max_entries=MAX_ENTRIES):
        if type(max_entries) is not int or not 1 <= max_entries <= self.MAX_ENTRIES:
            raise GameAssetError('config', 'Invalid private validated-block cache bound')
        self._maximum = max_entries
        self._seen = OrderedDict()
        self._lock = Lock()
        self._operations = RLock()
        self._depth = 0
        self._owner = None

    @contextmanager
    def operation(self, check=lambda: None):
        # Native package calls are serialized; nested checked()/inspect()
        # calls share only this in-flight operation's fresh grammar facts.
        while True:
            check()
            if self._operations.acquire(timeout=0.05):
                break
        try:
            check()
            outer = self._depth == 0
            if outer:
                self._seen.clear()
                self._owner = get_ident()
            self._depth += 1
            try:
                yield self
            finally:
                self._depth -= 1
                if outer:
                    self._seen.clear()
                    self._owner = None
        finally:
            self._operations.release()

    def decode(self, raw, expected, method, limit, check):
        if (type(raw) is not bytes or type(expected) is not int
                or type(method) is not int or method not in (2, 3)
                or type(limit) is not int or not 0 <= expected <= limit <= MAX_INDEX
                or not 0 < len(raw) <= MAX_INDEX or expected > len(raw) * 1024):
            raise GameAssetError('compression', 'Native LZ4 block exceeds its explicit budget')
        check()
        key = (len(raw), expected, method, limit, sha256(raw).digest())
        check()
        with self._lock:
            active = self._depth > 0 and self._owner == get_ident()
            found = active and self._seen.get(key) is True
            if found:
                self._seen.move_to_end(key)
        if found:
            try:
                from lz4.block import LZ4BlockError, decompress
            except ImportError:
                output = strict_decode(raw, expected, limit, check)
            else:
                check()
                try:
                    output = b'' if expected == 0 else decompress(raw, uncompressed_size=expected)
                except LZ4BlockError:
                    output = strict_decode(raw, expected, limit, check)
        else:
            output = strict_decode(raw, expected, limit, check)
        check()
        if type(output) is not bytes or len(output) != expected:
            raise GameAssetError('compression', 'Native LZ4 output differs from its exact declared length')
        if not found and active:
            with self._lock:
                self._seen[key] = True
                while len(self._seen) > self._maximum:
                    self._seen.popitem(last=False)
        return output
