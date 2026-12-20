# SPDX-License-Identifier: GPL-3.0-only
"""Verified Japanese StringTables and textures in local UnityFS packages."""

from collections import defaultdict
from contextlib import contextmanager
from hashlib import sha256
from pathlib import PurePosixPath
import os
from scriptneko.sdk import ArchiveIndex, NativePackageContext
from plugins.vn_unity_container import investigations_catalog as wire
from plugins.vn_unity_container.snapshot import same
from plugins.vn_unity_container.freeze import mapping
from plugins.vn_unity_container.archive import _write, _size
from .text import Text, CFG
from .art import Art, IMAGES, need, read, emit
from .tables import Tables

ROOT = "Natsume Yujincho_Data/"
AA = ROOT + "StreamingAssets/aa/"
CAT = AA + "catalog.json"
SET = AA + "settings.json"
BD = AA + "StandaloneWindows64/"
DATA = ROOT + "data.unity3d"
JA = BD + "localization-string-tables-japanese(ja)_assets_all.bundle"


class Catalog(wire.Catalog):
    max_bytes = 32 * 1024**2


def identity(stream):
    try:
        s = os.fstat(stream.fileno())
        return (s.st_dev, s.st_ino)
    except OSError, ValueError, AttributeError:
        return id(stream)


def blocks(src):
    src.seek(0)
    while True:
        chunk = src.read(65536)
        if not chunk:
            break
        yield chunk


def catalog(src):
    need(_size(src) <= Catalog.max_bytes)
    return Catalog(read(src, 0, _size(src)))


class Package:
    version = "1.0.0"
    api_version = 2
    batch_read_api_version = 1
    can_write = True
    codec_id = "vn_natsume:native"

    def __init__(self, cancellation=None):
        self.art = Art(cancellation)
        self.cancel = cancellation

    def validate_config(self, config):
        need(mapping(config) == CFG)

    def validate_context(self, config, *, context):
        self.validate_config(config)
        need(type(context) is NativePackageContext)

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        files = mapping(sources, 161)
        need({CAT, SET, JA} <= set(files))
        need(0 < _size(files[SET]) <= 65536)
        settings = wire.parsed(read(files[SET], 0, _size(files[SET])))
        (loc,) = settings["m_CatalogLocations"]
        need(
            settings["m_AddressablesVersion"] == "1.22.3"
            and not loc["m_Dependencies"]
            and loc["m_InternalId"]
            == "{UnityEngine.AddressableAssets.Addressables.RuntimePath}/catalog.json"
        )
        cat = catalog(files[CAT])
        bundles = set(files) - {SET, CAT, DATA}
        need(all(file == BD + PurePosixPath(file).name for file in bundles))
        targets = cat.targets(tuple(file[len(BD) :] for file in bundles))
        members = []
        hashes = []
        for i, (name, src) in enumerate(sorted(files.items())):
            need(0 < _size(src) <= 1024**3)
            digest = sha256()
            for chunk in blocks(src):
                digest.update(chunk)
            hashes.append((name, digest.digest()))
            if name in (SET, CAT):
                continue
            if name != DATA:
                opt = targets[name[len(BD) :]]
                need(opt.size == _size(src) and opt.crc == 0)
            if name == JA:
                members.extend(Tables(src, self.cancel).members(name))
            else:
                members.extend(self.art.inspect(src, name, i))
        return ArchiveIndex(self.codec_id, tuple(members), tuple(hashes))

    def capture(self, sources, index, config, context):
        fresh = self.inspect(sources, config, context=context)
        need(same(fresh, index))
        return fresh

    def read_member(self, sources, index, key, output, config, *, context):
        @contextmanager
        def single(_):
            yield output

        self.read_members(sources, index, (key,), single, config, context=context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        files = mapping(sources, 161)
        fresh = self.capture(files, index, config, context)
        need(type(keys) is tuple and len(keys) == len(set(keys)))
        active = None
        protected = {identity(f) for f in files.values()}
        for key in keys:
            m = fresh.member(key)
            name = m.state[1]
            src = files[name]
            if active != name:
                current = (
                    Tables(src, self.cancel) if name == JA else self.art.reader(src)
                )
                active = name
            with open_output(key) as out:
                need(identity(out) not in protected)
                if name == JA:
                    emit(out, current.payload(m.state[2]))
                else:
                    self.art.read(src, m, out, current)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        files = mapping(sources, 161)
        fresh = self.capture(files, index, config, context)
        changes = mapping(replacements)
        outputs = mapping(outputs, 161)
        need(set(outputs) == set(files))
        used = {identity(f) for f in (*files.values(), *changes.values())}
        for out in outputs.values():
            sig = identity(out)
            need(sig not in used)
            used.add(sig)
        byfile = defaultdict(list)
        for key, body in changes.items():
            m = fresh.member(key)
            byfile[m.state[1]].append((m, body))
        updates = {}
        for file, src in files.items():
            if file == CAT:
                continue
            out = outputs[file]
            if file not in byfile:
                for block in blocks(src):
                    _write(out, block)
                continue
            if file == JA:
                data = Tables(src, self.cancel).rebuild(byfile[file])
                size = len(data)
                emit(out, data)
            else:
                _, size = self.art.rebuild(src, byfile[file], out)
            if file != DATA and size != _size(src):
                # Native CRC is zero on this exact release, checked at import.
                updates[file[len(BD) :]] = (0, size)
        cat = catalog(files[CAT])
        emit(outputs[CAT], cat.update(updates) if updates else cat.raw)


def setup(context):
    context.register_format(Text())
    context.register_package_codec(Package())
    for codec in IMAGES:
        context.register_image_codec(codec())
