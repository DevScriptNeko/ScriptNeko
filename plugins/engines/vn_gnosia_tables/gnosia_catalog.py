# SPDX-License-Identifier: GPL-3.0-only
"""GNOSIA, local Addressables 1.16.15 (2019.4.17f1, Windows).

Input and return values are bytes. Bundle names in the change mapping are
basenames. The caller computes native CRC32 on *uncompressed* bundle data and
the physical output size. The catalogue's MD5 is an engine cache identifier.
Rebuilding does not run providers, touch user caches or change loader settings.
"""
from hashlib import md5, sha256
from io import BytesIO
import re
from struct import unpack_from

from scriptneko.sdk import GameAssetError
from plugins.vn_unity_container import extended_bundle, investigations_catalog as addr, serialized
from plugins.vn_unity_container.freeze import mapping

ROOT = 'Gnosia_Data/StreamingAssets/aa/'
BUILDS = ROOT + 'StandaloneWindows64/'
SETTINGS = ROOT + 'settings.json'
BUNDLE = ROOT + 'catalog.bundle'
LOOSE = BUILDS + 'catalog_2022.02.16.01.31.52.json'
CHECKSUM = LOOSE[:-5] + '.hash'
UNITY = '2019.4.17f1'
CONFIG = {'variant': extended_bundle.VARIANT}
SERIAL = {'variant': serialized.VARIANT, 'unity_version': UNITY}
SETTINGS_SHA = '40506096f9b59e727d87801f3f01a90e12846d57437536201684c55aeea85e67'
OWNER_SHA = '5c9320f5ea10064977f5db7ca10f9f5214391d9654578b94b6ea73ccfb9fdabf'
CAB = 'CAB-13e414cb40348034127bb33e735a0d8c'
TEXT = b'\x07\x00\x00\x00catalog\x00'
TYPE_PREFIX = (b'\x07' + bytes([len(addr.ASSEMBLY)]) + addr.ASSEMBLY.encode('ascii') +
               bytes([len(addr.OPTIONS)]) + addr.OPTIONS.encode('ascii'))
FIELDS = {'m_Hash', 'm_Crc', 'm_Timeout', 'm_ChunkedTransfer', 'm_RedirectLimit',
          'm_RetryCount', 'm_BundleName', 'm_BundleSize', 'm_UseCrcForCachedBundles'}
MAX_JSON = 1024**2
MAX_BUNDLE = 16 * MAX_JSON


def require(ok, message):
    if not ok:
        raise GameAssetError('catalog', message)


class Catalog(addr.Catalog):
    """Reuse the SDK's append-only, pointer-preserving catalogue update."""
    max_bytes = MAX_JSON

    def option(self, ordinal):
        offset = self.rows[ordinal][4]
        length = offset + len(TYPE_PREFIX)
        start = length + 4
        require(offset >= 0 and start <= len(self.extra) and self.extra[offset:length] == TYPE_PREFIX,
                'Invalid Addressables 1.16 request type or offset')
        size, = unpack_from('<i', self.extra, length)
        require(2 <= size <= 32768 and size % 2 == 0 and start + size <= len(self.extra),
                'Invalid Addressables 1.16 option length')
        try:
            raw = self.extra[start:start + size].decode('utf-16le').encode('utf-8')
        except UnicodeError as error:
            raise GameAssetError('catalog', 'Invalid UTF-16LE bundle request') from error
        opts = addr.parsed(raw)
        require(type(opts) is dict and opts.keys() == FIELDS, 'Unexpected bundle request fields')
        crc, count = opts['m_Crc'], opts['m_BundleSize']
        require(type(crc) is int and 0 < crc <= 0xffffffff and type(count) is int and 0 < count <= 16 * 1024**3,
                'Expected a nonzero CRC and a bounded physical bundle size')
        require(opts['m_UseCrcForCachedBundles'] is True and opts['m_ChunkedTransfer'] is False
                and all(type(opts[k]) is int and opts[k] == v for k, v in
                        (('m_Timeout', 0), ('m_RedirectLimit', -1), ('m_RetryCount', 0))),
                'Native CRC policy or request flags changed')
        require(all(type(opts[k]) is str and re.fullmatch('[a-f0-9]{32}', opts[k])
                    for k in ('m_Hash', 'm_BundleName'))
                and self.ids[self.rows[ordinal][0]].endswith('_' + opts['m_Hash'] + '.bundle'),
                'Native filename and bundle identity differ')
        return addr.Target('', ordinal, offset, length, start, size, crc, count)

    def validate(self):
        names = []
        for row in self.rows:
            if self.providers[row[1]] != addr.PROVIDER:
                require(row[4] == -1, 'Unexpected options for a non-bundle location')
                continue
            path = self.ids[row[0]]
            require(path.startswith(addr.PREFIX), 'Expected only local Windows bundle locations')
            names.append(path[len(addr.PREFIX):])
        require(len(self.rows) == 2158 and len(names) == 19, 'Select the verified GNOSIA catalogue')
        targets = self.targets(names)
        bounds = sorted((t.data_offset, t.json_offset + t.json_size) for t in targets.values())
        require(all(a[1] <= b[0] for a, b in zip(bounds, bounds[1:])), 'Overlapping bundle requests')
        return targets


def _member(codec, source, index, member, config):
    result = BytesIO()
    codec.read_member(source, index, member.key, result, config)
    return result.getvalue()


def _open(raw):
    require(type(raw) is bytes and 0 < len(raw) <= MAX_BUNDLE
            and raw.startswith(b'UnityFS\x00\x00\x00\x00\x075.x.x\x00' + UNITY.encode('ascii') + b'\x00'),
            'Select the verified GNOSIA UnityFS catalogue')
    bundle = extended_bundle.PlainUnityFSArchiveCodec()
    original = BytesIO(raw)
    outer = bundle.inspect(original, CONFIG)
    state = outer.state
    require(len(outer.members) == 1 and outer.members[0].name == CAB and outer.members[0].state.flags == 4
            and state.flags == 67 and not any(state.metadata[:16]) and state.expanded <= MAX_BUNDLE
            and state.blocks and state.blocks[0].flags == 65 and not any(b.flags for b in state.blocks[1:]),
            'Unexpected GNOSIA catalogue storage layout')
    contents = BytesIO(_member(bundle, original, outer, outer.members[0], CONFIG))
    serial = serialized.SerializedArchiveCodec()
    inner = serial.inspect(contents, SERIAL)
    require([(m.state.class_id, m.state.path_id) for m in inner.members] ==
            [(142, 1), (49, 8402902363288549212)], 'Unexpected native catalogue objects')
    owner, text = inner.members
    require(sha256(_member(serial, contents, inner, owner, SERIAL)).hexdigest() == OWNER_SHA,
            'Native catalogue owner metadata changed')
    payload = _member(serial, contents, inner, text, SERIAL)
    require(payload.startswith(TEXT) and len(payload) >= 16, 'Missing catalogue TextAsset')
    n, = unpack_from('<I', payload, 12)
    require(n <= MAX_JSON and len(payload) == 16 + n + (-n % 4) and not any(payload[16 + n:]),
            'Invalid TextAsset extent or padding')
    catalog = Catalog(payload[16:16 + n])
    catalog.validate()
    return catalog, bundle, original, outer, serial, contents, inner


def read_catalog(bundle):
    """Return a validated catalogue. Its raw property holds the exact JSON."""
    return _open(bundle)[0]


def update_catalog(bundle, changes):
    """Return the native UnityFS bytes after changing local CRCs and sizes."""
    catalog, archive, original, outer, serial, contents, inner = _open(bundle)
    try:
        frozen = mapping(changes, 19)
    except ValueError as error:
        raise GameAssetError('catalog', 'Expected a stable bundle change mapping') from error
    updates = {}
    for name, pair in frozen.items():
        require(type(pair) in (tuple, list) and len(pair) == 2 and all(type(n) is int and n > 0 for n in pair),
                'Supply a positive CRC and physical size for each edited bundle')
        updates[name] = tuple(pair)
    edited = catalog.update(updates)
    if edited == catalog.raw:
        return bundle
    body = TEXT + len(edited).to_bytes(4, 'little') + edited + bytes(-len(edited) % 4)
    cab, output = BytesIO(), BytesIO()
    serial.rebuild(contents, inner, {inner.members[1].key: BytesIO(body)}, cab, SERIAL)
    archive.rebuild(original, outer, {outer.members[0].key: cab}, output, CONFIG)
    result = output.getvalue()
    require(read_catalog(result).raw == edited, 'Catalogue failed native bundle readback')
    return result


def cache_digest(raw):
    return md5(raw, usedforsecurity=False).hexdigest().encode('ascii')


def validate_set(settings, bundle, loose, digest):
    """Require the original loader settings, paired JSON and cache marker."""
    require(type(settings) is bytes and len(settings) <= 65536 and sha256(settings).hexdigest() == SETTINGS_SHA,
            'Unexpected GNOSIA local catalogue settings')
    catalog = read_catalog(bundle)
    require(type(loose) is bytes and catalog.raw == loose and type(digest) is bytes
            and cache_digest(loose) == digest, 'Catalogue bundle, JSON and native cache marker disagree')
    return catalog


def update_set(settings, bundle, loose, digest, changes):
    """Return (catalog.bundle, catalog_*.json, catalog_*.hash) for atomic export."""
    validate_set(settings, bundle, loose, digest)
    result = update_catalog(bundle, changes)
    updated = read_catalog(result).raw
    return result, updated, cache_digest(updated)
