# SPDX-License-Identifier: GPL-3.0-only
"""Scoped local Addressables1.19.19 CRC updates, preserving all other options."""

from hashlib import sha256
from struct import pack, pack_into
import base64, json, re
from .investigations_catalog import (
    Catalog as WireCatalog,
    PROVIDER,
    ASSEMBLY,
    MAX_CATALOG,
    replaced,
    number,
    fail,
)
from .coffee2_catalog import record, invariant, canonical

PREFIX = "{UnityEngine.AddressableAssets.Addressables.RuntimePath}/StandaloneWindows/"


def digest(value):
    return sha256(value).hexdigest()


def locations(wire):
    result = {}
    for ordinal, row in enumerate(wire.rows):
        if not (
            0 <= row[0] < len(wire.ids)
            and 0 <= row[1] < len(wire.providers)
            and 0 <= row[6] < len(wire.types)
        ):
            fail("Native catalogue row indices exceed their tables")
        if wire.providers[row[1]] != PROVIDER:
            continue
        path = wire.ids[row[0]].replace("\\", "/")
        if not path.startswith(PREFIX):
            fail("Select the reviewed local Please Be Happy bundle paths")
        name = path[len(PREFIX) :]
        if (
            re.fullmatch("[0-9a-f]{32}\\.bundle", name) is None
            or name in result
            or row[4] < 0
        ):
            fail("Native bundle locations must be unique bounded local files")
        if wire.types[row[6]] != {
            "m_AssemblyName": ASSEMBLY,
            "m_ClassName": "UnityEngine.ResourceManagement.ResourceProviders.IAssetBundleResource",
        }:
            fail("Native bundle location type changed")
        result[name] = (ordinal, record(wire.extra, row[4]))
    return result


def make_template(raw, mutable_names):
    """Build-time format facts; no game content is embedded in the template."""
    wire = WireCatalog(raw)
    found = locations(wire)
    names = tuple(sorted(mutable_names))
    if not names or len(set(names)) != len(names) or set(names) - set(found):
        fail("Invalid reviewed mutable bundle names")
    masked = bytearray(wire.entries)
    targets = []
    for name in names:
        ordinal, current = found[name]
        if not current["options"]["m_Crc"]:
            fail("Original native CRC checks must be enabled")
        pack_into("<i", masked, 4 + ordinal * 28 + 16, 0)
        targets.append(
            {
                "name": name,
                "entry": ordinal,
                "original_offset": current["offset"],
                "invariant_sha256": invariant(current["options"]),
            }
        )
    return {
        "targets": targets,
        "entry_bytes": len(wire.entries),
        "masked_entries_sha256": digest(masked),
        "extra_prefix_bytes": len(wire.extra),
        "extra_prefix_sha256": digest(wire.extra),
        "root_invariant_sha256": digest(
            canonical(
                {
                    k: v
                    for k, v in wire.value.items()
                    if k not in ("m_EntryDataString", "m_ExtraDataString")
                }
            )
        ),
    }


class PleaseHappyCatalog:
    def __init__(self, raw, template):
        template = json.loads(json.dumps(template))
        self.raw = raw
        self.template = template
        self.wire = WireCatalog(raw)
        wire = self.wire
        if (
            digest(
                canonical(
                    {
                        k: v
                        for k, v in wire.value.items()
                        if k not in ("m_EntryDataString", "m_ExtraDataString")
                    }
                )
            )
            != template["root_invariant_sha256"]
            or len(wire.entries) != template["entry_bytes"]
        ):
            fail("Native catalogue immutable location metadata changed")
        prefix = template["extra_prefix_bytes"]
        if (
            type(prefix) is not int
            or not 1 <= prefix <= len(wire.extra)
            or digest(wire.extra[:prefix]) != template["extra_prefix_sha256"]
        ):
            fail("Original native catalogue metadata prefix changed")
        found = locations(wire)
        masked = bytearray(wire.entries)
        self.active = {}
        self.original = {}
        tails = {}
        for target in template["targets"]:
            name = target["name"]
            ordinal, current = found.get(name, (-1, None))
            if ordinal != target["entry"] or current is None:
                fail("Reviewed native bundle identity changed")
            pack_into("<i", masked, 4 + ordinal * 28 + 16, 0)
            if (
                not current["options"]["m_Crc"]
                or invariant(current["options"]) != target["invariant_sha256"]
            ):
                fail("Native CRC was disabled or unrelated bundle options changed")
            offset = current["offset"]
            if offset < prefix and offset != target["original_offset"]:
                fail("Native bundle option pointer changed outside its owned tail")
            if offset >= prefix:
                if offset in tails:
                    fail("Owned native CRC records cannot alias")
                tails[offset] = name
            self.active[name] = current
            original = record(wire.extra, target["original_offset"])
            if (
                original["end"] > prefix
                or invariant(original["options"]) != target["invariant_sha256"]
            ):
                fail("Original native option identity changed")
            self.original[name] = original
        if digest(masked) != template["masked_entries_sha256"]:
            fail("Unrelated native catalogue location rows changed")
        position = prefix
        while position < len(wire.extra):
            if position not in tails:
                fail("Unknown or unreferenced native appended catalogue data")
            current = record(wire.extra, position)
            if self.active[tails[position]]["end"] != current["end"]:
                fail("Owned catalogue option extent changed")
            position = current["end"]
        if position != len(wire.extra):
            fail("Native catalogue appended records overlap")

    def update(self, updates):
        if type(updates) is not dict or set(updates) - set(self.active):
            fail("Only reviewed native bundle CRC/size pairs may change")
        for value in updates.values():
            if (
                type(value) is not tuple
                or len(value) != 2
                or type(value[0]) is not int
                or not 1 <= value[0] <= 0xFFFFFFFF
                or type(value[1]) is not int
                or not 1 <= value[1] <= 16 * 1024**3
            ):
                fail(
                    "Native CRC checks must stay enabled with exact bounded file sizes"
                )
        if all(
            pair
            == (
                self.active[name]["options"]["m_Crc"],
                self.active[name]["options"]["m_BundleSize"],
            )
            for name, pair in updates.items()
        ):
            return self.raw
        wire = self.wire
        extra = bytearray(wire.extra[: self.template["extra_prefix_bytes"]])
        entries = bytearray(wire.entries)
        for target in sorted(self.template["targets"], key=lambda t: t["entry"]):
            name = target["name"]
            active = self.active[name]
            original = self.original[name]
            crc, size = updates.get(
                name, (active["options"]["m_Crc"], active["options"]["m_BundleSize"])
            )
            if (crc, size) == (
                original["options"]["m_Crc"],
                original["options"]["m_BundleSize"],
            ):
                offset = target["original_offset"]
            else:
                old = (
                    wire.extra[active["json_offset"] : active["end"]]
                    .decode("utf-16le")
                    .encode("utf8")
                )
                encoded = (
                    number(number(old, "m_Crc", crc), "m_BundleSize", size)
                    .decode("utf8")
                    .encode("utf-16le")
                )
                payload = (
                    wire.extra[active["offset"] : active["length_offset"]]
                    + pack("<i", len(encoded))
                    + encoded
                )
                offset = len(extra)
                extra.extend(payload)
            pack_into("<i", entries, 4 + target["entry"] * 28 + 16, offset)
        if len(extra) > MAX_CATALOG:
            fail("Owned native catalogue option tail exceeds its byte budget")
        output = replaced(
            replaced(
                self.raw, "m_EntryDataString", base64.b64encode(entries).decode("ascii")
            ),
            "m_ExtraDataString",
            base64.b64encode(extra).decode("ascii"),
        )
        checked = PleaseHappyCatalog(output, self.template)
        if any(
            (
                checked.active[name]["options"]["m_Crc"],
                checked.active[name]["options"]["m_BundleSize"],
            )
            != value
            for name, value in updates.items()
        ):
            fail("Native catalogue CRC updates did not reproduce requested values")
        return output
