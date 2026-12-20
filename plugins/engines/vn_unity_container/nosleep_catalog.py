# SPDX-License-Identifier: GPL-3.0-only
"""Independent bounded Addressables v2 catalogue fields for one native bundle.

Field facts reviewed in the official Unity Addressables 2.3.1 package. Its Unity
Companion implementation is not included or translated. This module walks
bounded offset tables and never executes providers or Unity assemblies.
"""

from dataclasses import dataclass
from struct import calcsize, unpack_from
from scriptneko.sdk import GameAssetError


def fail(message):
    raise GameAssetError("catalog", message)


@dataclass(frozen=True)
class Target:
    crc_offset: int
    size_offset: int
    crc: int
    size: int


class Catalog:
    def __init__(self, raw):
        if type(raw) is not bytes or not 192 <= len(raw) <= 4 * 1024**2:
            fail("Native catalogue exceeds its exact bounded shape")
        self.raw = raw
        self.strings = {}
        self.string_bytes = 0
        magic, version, self.keys, *_ = self.values(0, "8I")
        if (magic, version) != (0x0DE38942, 2):
            fail("Only the exact little-endian binary catalogue v2 is qualified")

    def values(self, at, shape):
        size = calcsize("<" + shape)
        if type(at) is not int or not 0 <= at <= len(self.raw) - size:
            fail("Native catalogue value is outside its byte extent")
        return unpack_from("<" + shape, self.raw, at)

    def vector(self, at, stride):
        if at == 0xFFFFFFFF:
            return ()
        (size,) = self.values(at - 4, "I")
        if size % stride or size > 2 * 1024**2 or at + size > len(self.raw):
            fail("Native catalogue vector exceeds its bounded extent")
        return range(at, at + size, stride)

    def plain(self, at):
        if at & 0x40000000:
            fail("Nested dynamic catalogue string is not qualified")
        offset = at & 0x3FFFFFFF
        (size,) = self.values(offset - 4, "I")
        if size > 65536 or offset + size > len(self.raw):
            fail("Native catalogue string exceeds its extent")
        try:
            return self.raw[offset : offset + size].decode(
                "utf-16le" if at & 0x80000000 else "ascii"
            )
        except UnicodeError as error:
            raise GameAssetError(
                "catalog", "Native catalogue string encoding is invalid"
            ) from error

    def text(self, at, separator):
        key = at, separator
        if key in self.strings:
            return self.strings[key]
        if at == 0xFFFFFFFF:
            fail("Required catalogue string is null")
        if not at & 0x40000000:
            result = self.plain(at)
        else:
            seen, parts = set(), []
            while at != 0xFFFFFFFF:
                if at in seen or len(seen) >= 1024:
                    fail("Cyclic or oversized catalogue string chain")
                seen.add(at)
                own, at = self.values(at & 0x3FFFFFFF, "II")
                parts.append(self.plain(own))
                if sum(map(len, parts)) + len(parts) > 65536:
                    fail("Expanded catalogue string exceeds its limit")
            result = separator.join(reversed(parts))
        if len(result) > 65536:
            fail("Expanded catalogue string exceeds its limit")
        self.string_bytes += len(result.encode("utf8"))
        if self.string_bytes > 8 * 1024**2 or len(self.strings) >= 100000:
            fail("Native catalogue strings exceed their aggregate budget")
        self.strings[key] = result
        return result

    def target(self, bundle_file):
        locations = set()
        keys = self.vector(self.keys, 8)
        if len(keys) > 100000:
            fail("Native catalogue has too many keys")
        groups = {self.values(at, "II")[1] for at in keys}
        visits = 0
        for group in groups:
            items = self.vector(group, 4)
            visits += len(items)
            if visits > 1000000:
                fail("Native catalogue graph exceeds its traversal budget")
            for item in items:
                locations.add(self.values(item, "I")[0])
            if len(locations) > 100000:
                fail("Native catalogue has too many locations")
        expected = (
            "{UnityEngine.AddressableAssets.Addressables.RuntimePath}/StandaloneWindows64/"
            + bundle_file.rsplit("/", 1)[-1]
        )
        found, options = [], []
        for at in locations:
            _, internal, provider, _, _, extra, _ = self.values(at, "7I")
            if extra == 0xFFFFFFFF:
                continue
            type_id, payload = self.values(extra, "II")
            _, class_id = self.values(type_id, "II")
            if (
                self.text(class_id, ".")
                != "UnityEngine.ResourceManagement.ResourceProviders.AssetBundleRequestOptions"
            ):
                continue
            path = self.text(internal, "/").replace("\\", "/")
            options.append((path, payload))
            if path != expected:
                continue
            if (
                self.text(provider, ".")
                != "UnityEngine.ResourceManagement.ResourceProviders.AssetBundleProvider"
            ):
                fail("Native bundle provider changed")
            _, _, crc, size, common = self.values(payload, "5I")
            _, _, _, flags = self.values(common, "hBBi")
            if flags & ~31 or flags & 8:
                fail("Only the reviewed native local-file bundle loader is qualified")
            found.append(Target(payload + 8, payload + 12, crc, size))
        if len(found) != 1:
            fail("Catalogue must name this exact native bundle once")
        (target,) = found
        if any(
            path != expected and payload + 8 == target.crc_offset
            for path, payload in options
        ):
            fail("Catalogue options are shared with a different bundle")
        return target
