# SPDX-License-Identifier: GPL-3.0-only
"""Native builtin textures with preserved catalogue CRC and hash integrity."""

from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
import re
from struct import pack_into

from scriptneko.sdk import ArchiveIndex, GameAssetError, NativePackageContext
from .archive import _aliases, _size, _write
from .freeze import configuration, mapping
from .snapshot import same
from .nosleep_complete import NoSleepAllBundle
from .nosleep_catalog import Catalog
from .catalog_hash import fingerprint

ROOT = "NoSleepForKanameDate_Data/StreamingAssets/aa/"
CATALOG = ROOT + "catalog.bin"
HASH = ROOT + "catalog.hash"
SETTINGS = ROOT + "settings.json"
VARIANT = "nosleep-unity6-builtin-native-crc-catalog-v1"


def fail(message):
    raise GameAssetError("catalog", message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            fail("Duplicate native catalogue settings keys are ambiguous")
        result[key] = value
    return result


@dataclass(frozen=True)
class State:
    native: ArchiveIndex
    hashes: tuple
    crc: int


class NoSleepBuiltinPackage:
    api_version, version, can_write = 2, "1.0.0", True
    batch_read_api_version = 1
    codec_id = "vn_unity_container:nosleep-builtin-catalog-textures"

    def __init__(self, cancellation=None):
        self.cancellation = cancellation
        self.inner = NoSleepAllBundle(cancellation)
        self.inner_config = {"variant": self.inner.variant}

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        try:
            config = configuration(config)
        except ValueError as error:
            raise GameAssetError(
                "config", "Invalid native catalogue configuration"
            ) from error
        if (
            set(config) != {"variant", "bundle_file"}
            or config["variant"] != VARIANT
            or type(config["bundle_file"]) is not str
            or not re.fullmatch(
                re.escape(ROOT)
                + r"StandaloneWindows64/[0-9a-f]{32}_unitybuiltinassets_[0-9a-f]{32}\.bundle",
                config["bundle_file"],
            )
        ):
            fail("Select the exact No Sleep builtin bundle and local catalogue")

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext:
            fail("Native catalogue package requires its original host context")

    def read(self, source, limit):
        size = _size(source)
        if not 0 < size <= limit:
            fail("Native catalogue source exceeds its limit")
        parts = []
        for at in range(0, size, 65536):
            self.check()
            source.seek(at)
            raw = source.read(min(65536, size - at))
            if type(raw) is not bytes or len(raw) != min(65536, size - at):
                fail("Native catalogue source changed while reading")
            parts.append(raw)
        if _size(source) != size:
            fail("Native catalogue source length changed")
        return b"".join(parts)

    def crc(self, source, index):
        from zlib import crc32

        value = 0
        for block in index.state.bundle_index.state.blocks:
            self.check()
            method = block.flags & 0x3F
            packed = self.inner.bundle._read(source, block.physical, block.stored)
            raw = self.inner.bundle._decode(
                packed, block.expanded, method, self.inner.bundle._block_limit(method)
            )
            value = crc32(raw, value)
        return value

    def snapshot(self, sources, config, context):
        try:
            sources, config = mapping(sources, 4), configuration(config)
        except ValueError as error:
            raise GameAssetError(
                "sources", "Invalid native catalogue input mapping"
            ) from error
        self.validate_context(config, context=context)
        bundle = config["bundle_file"]
        expected = {bundle, CATALOG, HASH, SETTINGS}
        if set(sources) != expected:
            fail(
                "Supply exactly the native bundle, catalogue, fingerprint and settings"
            )
        names = sorted(sources)
        if any(
            _aliases(sources[left], sources[right])
            for n, left in enumerate(names)
            for right in names[n + 1 :]
        ):
            fail("Native catalogue sources must be distinct files")
        data = {
            name: self.read(
                sources[name],
                (
                    64 * 1024**2
                    if name == bundle
                    else 4 * 1024**2 if name == CATALOG else 65536
                ),
            )
            for name in names
        }
        try:
            settings = json.loads(data[SETTINGS], object_pairs_hook=unique_object)
            (location,) = settings["m_CatalogLocations"]
            if (
                settings["m_AddressablesVersion"] != "2.3.1"
                or location["m_Dependencies"] != []
                or location["m_InternalId"]
                != "{UnityEngine.AddressableAssets.Addressables.RuntimePath}/catalog.bin"
                or location["m_Provider"]
                != "UnityEngine.AddressableAssets.ResourceProviders.ContentCatalogProvider"
            ):
                fail("Only the qualified direct local catalogue loader is supported")
        except (ValueError, KeyError, TypeError) as error:
            raise GameAssetError(
                "catalog", "Native local catalogue settings changed"
            ) from error
        if fingerprint(data[CATALOG]) != data[HASH]:
            fail("Native catalogue fingerprint does not match its content")
        catalog = Catalog(data[CATALOG])
        target = catalog.target(bundle)
        native = self.inner.inspect(BytesIO(data[bundle]), self.inner_config)
        crc = self.crc(BytesIO(data[bundle]), native)
        if not target.crc or target.crc != crc or target.size != len(data[bundle]):
            fail("Native bundle CRC or length differs from its catalogue")
        hashes = tuple(
            (name, sha256(raw).hexdigest()) for name, raw in sorted(data.items())
        )
        index = ArchiveIndex(self.codec_id, native.members, State(native, hashes, crc))
        return index, data

    def inspect(self, sources, config, *, context):
        return self.snapshot(sources, config, context)[0]

    def checked(self, sources, index, config, context):
        fresh, data = self.snapshot(sources, config, context)
        if type(index) is not ArchiveIndex or not same(fresh, index):
            fail("Native catalogue or builtin texture source changed")
        return fresh, data

    def read_member(self, sources, index, key, output, config, *, context):
        @contextmanager
        def opened(_):
            yield output

        self.read_members(sources, index, (key,), opened, config, context=context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        try:
            sources, config = mapping(sources, 4), configuration(config)
        except ValueError as error:
            raise GameAssetError(
                "sources", "Invalid native catalogue read mapping"
            ) from error
        fresh, data = self.checked(sources, index, config, context)

        @contextmanager
        def guarded(key):
            with open_output(key) as out:
                if any(_aliases(out, source) for source in sources.values()):
                    fail("Native builtin projection aliases an original source")
                yield out

        self.inner.read_members(
            BytesIO(data[config["bundle_file"]]),
            fresh.state.native,
            keys,
            guarded,
            self.inner_config,
        )
        self.checked(sources, index, config, context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        try:
            sources, config = mapping(sources, 4), configuration(config)
        except ValueError as error:
            raise GameAssetError(
                "sources", "Invalid native catalogue rebuild mapping"
            ) from error
        fresh, data = self.checked(sources, index, config, context)
        try:
            outputs, replacements = mapping(outputs, 4), mapping(
                replacements, len(index.members)
            )
        except ValueError as error:
            raise GameAssetError(
                "sources", "Invalid native builtin output mapping"
            ) from error
        if set(outputs) != set(sources) or replacements.keys() - {
            m.key for m in index.members
        }:
            fail(
                "Native builtin export requires every physical output and known image keys"
            )
        out = list(outputs.values())
        for n, stream in enumerate(out):
            if (
                _size(stream)
                or stream.tell() != 0
                or any(
                    _aliases(stream, other)
                    for other in out[n + 1 :] + list(sources.values())
                )
            ):
                fail("Native builtin outputs must be fresh distinct files")
        if any(
            _aliases(value, reserved)
            for value in replacements.values()
            for reserved in [*sources.values(), *out]
        ):
            fail("Native builtin replacement aliases an original or output")
        bundle = config["bundle_file"]
        rebuilt = BytesIO()
        self.inner.rebuild(
            BytesIO(data[bundle]),
            fresh.state.native,
            replacements,
            rebuilt,
            self.inner_config,
        )
        changed = rebuilt.getvalue()
        if changed != data[bundle]:
            native = self.inner.inspect(BytesIO(changed), self.inner_config)
            crc = self.crc(BytesIO(changed), native)
            if not crc:
                fail("Edited builtin data must retain an active nonzero CRC check")
            target = Catalog(data[CATALOG]).target(bundle)
            if len(changed) > 0xFFFFFFFF:
                fail("Native builtin size exceeds its catalogue field")
            updated = bytearray(data[CATALOG])
            pack_into("<I", updated, target.crc_offset, crc)
            pack_into("<I", updated, target.size_offset, len(changed))
            data[bundle], data[CATALOG] = changed, bytes(updated)
            data[HASH] = fingerprint(data[CATALOG])
            checked = Catalog(data[CATALOG]).target(bundle)
            if (checked.crc, checked.size) != (crc, len(changed)):
                fail(
                    "Edited catalogue did not retain its exact native integrity fields"
                )
        self.checked(sources, index, config, context)
        for name, stream in outputs.items():
            for at in range(0, len(data[name]), 65536):
                self.check()
                _write(stream, data[name][at : at + 65536])
        self.checked(sources, index, config, context)


# Additional fixed-layout classes for the optional 1.20 profiles.
from .nosleep_complete import NoSleepAllPhysical
from .nosleep_hdr import Carrier, Patch, require

def freeze_inputs(config, replacements):
    try:
        return configuration(config), mapping(replacements)
    except ValueError as exc:
        raise GameAssetError('config','Invalid fixed-layout transaction') from exc

def native(record, stream, member, original, out, read):
    entry = record.state
    require(not _aliases(stream, original) and not _aliases(stream, out) and
            _size(stream) == member.size, 'Invalid normalized texture source')
    raw = read(stream, 0, member.size)
    require(read(stream, 0, member.size) == raw and _size(stream) == member.size,
            'Texture stream changed', 'conflict')
    require(raw.startswith(entry.prefix) and raw.endswith(entry.tail) and
            len(raw) == len(entry.prefix) + entry.layout.byte_count + len(entry.tail),
            'Native texture header, extent or trailer changed', 'metadata')
    return raw[len(entry.prefix):len(entry.prefix) + entry.layout.byte_count]

def positions(index):
    offsets = {m.name: m.state for m in index.state.bundle_index.members}
    result = {}
    ranges = []
    for m in index.members:
        g = index.state.groups[m.state.group]
        record = g.texture_index.member(m.state.member_key)
        e = record.state
        n = offsets[e.pixel_file]
        require(0 <= e.pixel_offset <= n.size - e.layout.byte_count, 'Unbounded texture')
        start = n.offset + e.pixel_offset
        ranges.append((start, start+e.layout.byte_count))
        result[m.key] = start, record
    ranges.sort()
    require(all(x[1] <= y[0] for x,y in zip(ranges,ranges[1:])),
            'Overlapping native texture locations', 'overlap')
    return result

class NoSleepFixed(NoSleepAllBundle):
    codec_id = 'vn_unity_container:nosleep-fixed-bundle'
    variant = 'nosleep-unity6-fixed-pixels-v1'

    def rebuild(self, source, index, replacements, output, config):
        config, changes = freeze_inputs(config, replacements)
        require(not _aliases(source,output) and _size(output) == 0, 'Independent empty output required')
        checked = self.checked(source,index,config)
        layout = positions(checked)
        require(changes.keys() <= layout.keys(), 'Unknown texture', 'unknown_member')
        carrier = Carrier(self.bundle.cancellation)
        from .nosleep_hdr import RangeReader
        outer = carrier.inspect(source)
        state = outer.state
        original = RangeReader(source,carrier,outer)
        require(state.nodes == checked.state.bundle_index.state.nodes, 'Unity node layout differs')
        patches = []
        for key,stream in changes.items():
            carrier._check()
            start,record = layout[key]
            pixels = native(record,stream,checked.member(key),source,output,self.package.serialized.read)
            for cursor in range(0,len(pixels),65536):
                carrier._check()
                part = pixels[cursor:cursor+65536]
                if original.read(start+cursor,len(part)) != part:
                    patches.append(Patch(start,start+len(pixels),BytesIO(pixels),0))
                    break
        self.checked(source,index,config)
        carrier.rebuild_blocks(source,state,tuple(sorted(patches,key=lambda x:x.start)),output)
        self.checked(source,index,config)

    
class NoSleepFixedBuiltin(NoSleepBuiltinPackage):
    codec_id = 'vn_unity_container:nosleep-fixed-builtin'
    def __init__(self,cancellation=None):
        super().__init__(cancellation)
        self.inner = NoSleepFixed(cancellation)
        self.inner_config = {'variant': self.inner.variant}


class NoSleepFixedPhysical(NoSleepAllPhysical):
    codec_id = 'vn_unity_container:nosleep-fixed-physical'

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        config, changes = freeze_inputs(config, replacements)
        try:
            sources,outputs = mapping(sources,17),mapping(outputs,17)
        except ValueError as exc:
            raise GameAssetError('sources','Invalid fixed-layout package inputs') from exc
        fresh = self.checked(sources,index,config,context)
        require(outputs.keys() == sources.keys(),'Expected the complete source pair')
        handles = list(sources.values())+list(outputs.values())
        require(not any(_aliases(s,t) for i,s in enumerate(handles) for t in handles[i+1:]),
                'Independent source and output streams required')
        require(all(_size(s)==0 and s.tell()==0 for s in outputs.values()),'The physical outputs must be empty')
        spans = {name:[] for name in sources}
        for member in fresh.members:
            e = member.state
            spans[e.pixel_file].append((e.pixel_offset,e.layout.byte_count,member.key))
        for name,rows in spans.items():
            rows.sort()
            require(all(0 <= start <= _size(sources[name])-size for start,size,_ in rows)
                    and all(a[0]+a[1]<=b[0] for a,b in zip(rows,rows[1:])),
                    'Invalid or overlapping texture range')
        frozen = {}
        for key,stream in changes.items():
            record = fresh.member(key)
            name = record.state.pixel_file
            require(not any(_aliases(stream,value) for value in handles),'A replacement aliases a native source')
            frozen[key] = native(record,stream,record,sources[name],outputs[name],self.serialized.read)
        self.checked(sources,index,config,context)
        for name,rows in spans.items():
            out = outputs[name]
            previous = 0
            for offset,size,key in rows:
                if key not in frozen:
                    continue
                for chunk in self.serialized.blocks(sources[name],previous,offset-previous):
                    _write(out,chunk)
                data = frozen[key]
                for i in range(0,len(data),65536):
                    self.serialized.check()
                    _write(out,data[i:i+65536])
                previous = offset+size
            for chunk in self.serialized.blocks(sources[name],previous,_size(sources[name])-previous):
                _write(out,chunk)
        self.checked(sources,index,config,context)
