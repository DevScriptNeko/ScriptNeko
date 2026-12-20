# SPDX-License-Identifier: GPL-3.0-only
"""Verified text-only subpackage of the exact Japanese Steam release.

The full package is inspected on both sides. Texture members are independent
of the Japanese bundle: their physical files, order and native descriptors
must stay identical. Only the table bundle and its catalogue may change.
"""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import ExitStack
from hashlib import sha256
import json
from threading import Event

from plugins.vn_natsume.plugin import BD, CAT, CFG, JA, SET, Tables, catalog
from plugins.vn_unity_container.snapshot import same

from .contracts import ArchiveIndex, GameAssetError

# SHA-256 of sorted (relative name, SHA-256) pairs in the stock profile.
_INVENTORY = '143ef2c3bdd956482180d529cd5348950cd3a0da6b6a9f91ea255cdae3fd2faf'
_TEXT_FILES = (CAT, JA, SET)


def _require(ok):
    if not ok:
        raise GameAssetError('export_verify', 'Natsume text export differs outside verified table edits')


def text_export(profile, spec, origins, index, pending):
    if ((profile.profile_id, profile.version) != ('profile_natsume:steam-windows-ja', '1.0.0')
            or not pending or spec.name != CAT or spec.archive.config != CFG
            or (spec.archive.codec_id, spec.archive.version) != ('vn_natsume:native', '1.0.0')
            or len(spec.files) != 161 or any(asset['kind'] != 'dialogue' for asset, *_ in pending.values())):
        return None
    pins = sorted((f.name, f.sha256) for f in spec.files)
    if sha256(json.dumps(pins).encode()).hexdigest() != _INVENTORY:
        return None
    _require(all(origins[name]['sha256'] == digest for name, digest in pins))
    _require(same(index.state, tuple((name, bytes.fromhex(digest)) for name, digest in pins)))
    return TextExport(index, pending)


class TextExport:
    def __init__(self, index, pending):
        self.full = index
        self.index = self._tables(index)
        _require(set(pending) <= {m.key for m in self.index.members})
        self.expected = dict(index.state)

    @staticmethod
    def select(files):
        return {name: files[name] for name in _TEXT_FILES}

    @staticmethod
    def _tables(index):
        files = {name for name, _ in index.state} - set(_TEXT_FILES)
        tables = []
        for m in index.members:
            state = m.state
            _require(type(state) is tuple)
            if len(state) == 3 and state[:2] == ('text', JA):
                _require(m.name == 'tables/' + state[2] + '.table')
                tables.append(m)
            else:
                _require(len(state) == 6 and state[0] == 'img' and state[1] in files)
        _require(len(tables) == 22 and len(index.members) == 4510)
        # The codec recaptures this index from the three streams on every
        # read and rebuild, including their SHA-256 and all native states.
        return ArchiveIndex(index.codec_id, tuple(tables),
                            tuple(pair for pair in index.state if pair[0] in _TEXT_FILES))

    def copy_unchanged(self, source, output, copy_file, checkpoint, report):
        """Copy independent physical files. Only the coordinator calls host callbacks."""
        names = [name for name in source if name not in _TEXT_FILES]
        stopped = Event()
        checkpoint()
        with ThreadPoolExecutor(max_workers=3, thread_name_prefix='natsume-copy') as pool:
            try:
                pending = {pool.submit(copy_file, source[name], output[name], cancel=stopped.is_set): name
                           for name in names}
                while pending:
                    checkpoint()
                    ready, _ = wait(pending, timeout=.05, return_when=FIRST_COMPLETED)
                    for future in ready:
                        name = pending.pop(future)
                        digest, _ = future.result()
                        self.verify_file(name, digest)
                        report(len(names) - len(pending), len(names))
            finally:
                # The pool must drain before the enclosing stream leases end.
                stopped.set()
        checkpoint()

    def verify(self, source, rebuilt, changed):
        for before, after in zip(self.full.members, rebuilt.members, strict=True):
            _require(same(before.state, after.state))
            if before.key not in changed:
                _require(before.size == after.size)
        # Pin the complete native bundle (including non-table objects) and
        # the only permitted Addressables change to canonical bytes.
        with ExitStack() as stack:
            edits = [(self.index.member(k), stack.enter_context(path.open('rb')))
                     for k, path in changed.items()]
            data = Tables(source[JA]).rebuild(edits)
        self.expected[JA] = sha256(data).digest()
        cat = catalog(source[CAT])
        self.expected[CAT] = sha256(cat.update({JA[len(BD):]: (0, len(data))})).digest()
        _require(same(rebuilt.state, tuple(sorted(self.expected.items()))))
        return self._tables(rebuilt)

    def verify_file(self, name, digest):
        # Check both the copy and the independent post-callback staged read.
        _require(self.expected[name].hex() == digest)
