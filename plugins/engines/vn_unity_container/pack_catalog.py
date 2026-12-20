# SPDX-License-Identifier: GPL-3.0-only
"""LMRR 615530, Windows local Addressables 2.7.3, prequalified 1.7 art + text.

The owning package pins the 740 input files and settings.json by SHA-256,
checks native edit provenance and supplies only changed, immutable streams.
Here the exact stock catalog also anchors paths and original request options.
Only the local, uncached catalogue is covered. Never modify player caches.
"""
from base64 import b64encode
from hashlib import sha256
import re
from struct import pack_into
from zlib import crc32

from scriptneko.sdk import GameAssetError
from .archive import _aliases, _size
from .bundle_textures import NodeStream, RangeReader
from .coffee2_catalog import record
from .freeze import mapping
from .investigations_catalog import Catalog, replaced
from .love_money_package import TextArchive
from .pack_catalog_hash import append_hash, fingerprint


STOCK = '69f05bf0e9a7ad7fe35a001200ddea6dba6b61eb9269a845d2a4e4bfeb4aaa4c'
SIDECAR = '2eef89df6cc1d8c984013daf6f4fa13c9c0b30b978d5e0877fe948338aee8231'
STOCK_BYTES = 4549394
EXTRA_PREFIX = 1546330
OPTIONS = 1838
LIMIT = 6 * 1024**2
BATCH = 256
NAME = re.compile(r'(?:modselector_(?:classic|modern)_assets_all_)?([0-9a-f]{32})\.bundle')
PREFIX = '{UnityEngine.AddressableAssets.Addressables.RuntimePath}\\StandaloneWindows64\\'
SINGLE = frozenset((
    '46461dd536697acd3c4520cbd92c692e.bundle',
    '1b413943a8ee1bb2c2165c3a3e9d3cfa.bundle',
    'c3fa78fbf64200306e30a9a20a1772ca.bundle',
))
TRIPLE = frozenset((
    '71283a9fdb3113c0f4c125f90f34df5c.bundle',
    'ae57e1e2eeaf63e7e4f1235d1d3c7e31.bundle',
    'ca1bd123946d7970a1b4061fed6c07bf.bundle',
))


def require(ok, message):
    if not ok:
        raise GameAssetError('catalog', message)


def _node_ranges(reader, member, start, cursor, checkpoint):
    """CRC covers *all* expanded bytes. Only referenced payloads feed version hashes."""
    first = member.state.offset + start
    end = member.state.offset + member.size
    require(cursor[0] <= first < end <= reader.state.expanded, 'Unexpected LMRR node extent')
    for stop, stride in ((first, 65536), (end, 4096)):
        while cursor[0] < stop:
            if checkpoint and (cursor[0] // stride) % 128 == 0:
                checkpoint()
            chunk = reader.read(cursor[0], min(stride, stop - cursor[0]))
            cursor[1] = crc32(chunk, cursor[1])
            cursor[0] += len(chunk)
            if stop == end:
                yield chunk


def _native(name, stream, checkpoint=None):
    """Inspect one bounded UnityFS file. Return options and the stable object shape."""
    require(type(name) is str and NAME.fullmatch(name), 'Unexpected LMRR bundle filename')
    size = _size(stream)
    require(0 < size <= 128 * 1024**2, 'LMRR bundle exceeds the reviewed byte budget')
    pos = stream.tell()
    try:
        if checkpoint:
            checkpoint()
        codec = TextArchive()
        idx = codec.bundle.inspect(stream, codec.bundle_config)
        reader = RangeReader(stream, codec.bundle, idx)
        require(0 < reader.state.expanded <= 128 * 1024**2, 'Unexpected expanded LMRR size')
        suffixes = ('',) if name in SINGLE else (('', '.resS', '.resource') if name in TRIPLE else ('', '.resS'))
        require(len(idx.members) == len(suffixes), 'Unexpected LMRR resource count')
        cab = idx.members[0]
        require(re.fullmatch(r'CAB-[0-9a-f]{32}', cab.name), 'Unexpected LMRR serialized node')
        serial = codec.inner.inspect(NodeStream(reader, cab.state), codec.serialized_config)
        require(0 < len(serial.members) <= 4096, 'Unexpected LMRR object count')
        start = serial.state.data_offset + min(m.state.relative_offset for m in serial.members)
        require(0 < start < cab.size, 'Invalid LMRR data offset')
        # Rebuild is append-only. A replaced CAB or .resS can follow a
        # retained resource on disk while its directory index stays fixed.
        # Walk the expanded stream once for CRC (including obsolete bytes),
        # but combine hashes in directory order, as in the original file.
        hashes = [None] * len(suffixes)
        cursor = [0, 0]
        for member, suffix in zip(idx.members, suffixes, strict=True):
            require(member.name == cab.name + suffix and member.state.flags == (0 if suffix else 4),
                    'Unexpected LMRR resource identity')
        for slot, member in sorted(enumerate(idx.members), key=lambda row: row[1].state.offset):
            require(cursor[0] <= member.state.offset, 'Overlapping LMRR storage nodes')
            skip = start if slot == 0 else 0
            hashes[slot] = append_hash(_node_ranges(reader, member, skip, cursor, checkpoint))
        require(cursor[0] == reader.state.expanded and _size(stream) == size and cursor[1] != 0,
                'Incomplete LMRR storage or zero native CRC')
        combined = append_hash(hashes)
        version = append_hash(combined[i:i+4] for i in range(0, 16, 4)).hex()
        return dict(m_Hash=version, m_Crc=cursor[1], m_BundleSize=size), (cab.name, len(serial.members))
    finally:
        stream.seek(pos)


def _checked_input(catalog, sidecar, streams, checkpoint):
    require(type(catalog) is bytes and STOCK_BYTES <= len(catalog) <= LIMIT
            and type(sidecar) is bytes and len(sidecar) == 32, 'Invalid LMRR catalogue bounds')
    try:
        captured = mapping(streams, 740)
    except ValueError as exc:
        raise GameAssetError('catalog', 'Invalid LMRR bundle selection') from exc
    require(all(NAME.fullmatch(k) for k in captured), 'Expected LMRR bundle basenames')
    require(fingerprint(catalog, checkpoint) == sidecar, 'LMRR catalogue fingerprint mismatch')
    return captured


def _targets(wire, names):
    targets = {}
    for start in range(0, len(names), BATCH):
        targets.update(wire.targets(names[start:start+BATCH]))
    for name, target in targets.items():
        row = wire.rows[target.entry]
        require(wire.ids[row[0]] == PREFIX + name, 'LMRR address changed')
    return targets


def _options(wire, target):
    options = record(wire.extra, target.data_offset)['options']
    require(options['m_Crc'] and options['m_UseCrcForCachedBundles'] is True
            and options['m_UseUWRForLocalBundles'] is False, 'Expected CRC-enabled local LMRR bundles')
    return options


def _apply(stock, desired):
    """Existing bounded catalogue editor, with one private transaction over all batches."""
    names = sorted(desired)
    before = _targets(stock, names)
    wire = stock
    for start in range(0, len(names), BATCH):
        part = names[start:start+BATCH]
        wire = Catalog(wire.update({n: (desired[n]['m_Crc'], desired[n]['m_BundleSize']) for n in part}))
    if not names:
        return stock.raw
    targets = _targets(wire, names)
    extra = bytearray(wire.extra)
    for name, target in targets.items():
        old = _options(stock, before[name])
        new = desired[name]
        require(old['m_Hash'] == NAME.fullmatch(name)[1] != new['m_Hash']
                and old['m_Crc'] != new['m_Crc'] and target.data_offset >= EXTRA_PREFIX,
                'Expected a distinct version and CRC for each LMRR change')
        a = target.json_offset
        b = a + target.json_size
        token = old['m_Hash'].encode('utf-16le')
        require(extra[a:b].count(token) == 1, 'Ambiguous LMRR bundle version')
        extra[a:b] = extra[a:b].replace(token, new['m_Hash'].encode('utf-16le'))
    result = replaced(wire.raw, 'm_ExtraDataString', b64encode(extra).decode('ascii'))
    require(len(result) <= LIMIT, 'Updated LMRR catalogue exceeds the approved size')
    fresh = Catalog(result)
    require(fresh.ids == stock.ids and fresh.extra.startswith(stock.extra)
            and {i for i, pair in enumerate(zip(fresh.rows, stock.rows, strict=True)) if pair[0] != pair[1]}
            == {t.entry for t in before.values()}, 'LMRR catalogue locations changed')
    for name, t in _targets(fresh, names).items():
        require(t.entry == before[name].entry and _options(fresh, t) ==
                dict(_options(stock, before[name]), **desired[name]), 'LMRR options failed fresh read')
    return result


def update_catalog(catalog_bytes, hash_bytes, changes, *, checkpoint=None):
    """Authorize exact stock options first. Never stack unrelated catalogue rewrites."""
    changes = _checked_input(catalog_bytes, hash_bytes, changes, checkpoint)
    require(sha256(catalog_bytes).hexdigest() == STOCK and sha256(hash_bytes).hexdigest() == SIDECAR,
            'Expected the original LMRR 615530 catalogue')
    stock = Catalog(catalog_bytes)
    targets = _targets(stock, sorted(changes))
    desired = {}
    for name, pair in changes.items():
        require(type(pair) is tuple and len(pair) == 2 and not _aliases(*pair), 'Expected independent LMRR streams')
        before, shape = _native(name, pair[0], checkpoint)
        options = _options(stock, targets[name])
        require(all(options[k] == v for k, v in before.items()), 'LMRR input does not match stock options')
        desired[name], changed_shape = _native(name, pair[1], checkpoint)
        require(shape == changed_shape, 'LMRR serialized file identity or object count changed')
    result = _apply(stock, desired)
    return result, fingerprint(result, checkpoint) if desired else hash_bytes


def verify_changed(catalog, hash_bytes, streams, *, checkpoint=None):
    """Reconstruct the only allowed catalogue from immutable bytes and changed streams."""
    streams = _checked_input(catalog, hash_bytes, streams, checkpoint)
    wire = Catalog(catalog)
    require(len(wire.rows) == 10592 and len(wire.extra) >= EXTRA_PREFIX, 'Unexpected LMRR table layout')
    entries = bytearray(wire.entries)
    pos = 0
    for i in range(OPTIONS):
        if checkpoint and i % 128 == 0:
            checkpoint()
        pack_into('<i', entries, 4 + 28*i + 16, pos)
        pos = record(wire.extra, pos)['end']
    require(pos == EXTRA_PREFIX, 'LMRR stock options prefix is incomplete')
    raw = replaced(catalog, 'm_EntryDataString', b64encode(entries).decode('ascii'))
    raw = replaced(raw, 'm_ExtraDataString', b64encode(wire.extra[:pos]).decode('ascii'))
    require(sha256(raw).hexdigest() == STOCK, 'LMRR catalogue has unrelated modifications')
    measured = {name: _native(name, stream, checkpoint)[0] for name, stream in streams.items()}
    require(_apply(Catalog(raw), measured) == catalog, 'LMRR catalogue and selected changes disagree')
    return True
