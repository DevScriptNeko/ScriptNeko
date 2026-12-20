# SPDX-License-Identifier: GPL-3.0-only
"""One localized Unity Addressables menu title, with exact catalogue integrity."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from struct import pack, pack_into, unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, NativePackageContext, Unit

from .archive import _aliases, _size, _write
from .catalog_hash import fingerprint
from .extended_bundle import PlainUnityFSArchiveCodec, VARIANT as BUNDLE
from .nosleep_catalog import Catalog
from .serialized import SerializedArchiveCodec, VARIANT as SERIALIZED
from .snapshot import same
from .unityfs_crc import uncompressed_crc32

ROOT = "PARANORMASIGHT_2_Data/StreamingAssets/aa/"
CATALOG, HASH, SETTINGS = (ROOT + name for name in ("catalog.bin", "catalog.hash", "settings.json"))
VARIANT = "mermaid-unity6-addressable-menu-title-v1"
SERIALIZED_CONFIG = {"variant": SERIALIZED, "unity_version": "6000.0.46f1"}
BUNDLE_CONFIG = {"variant": BUNDLE}
SETTINGS_SHA = "72d261026567300d5b73ec990e0b0a041343b6587fddb62627a70c69058d1f00"
MAX_TITLE = 4096
KEY = "main-menu-title"
FORMAT = "vn_unity_container:mermaid-menu-title-text"


@dataclass(frozen=True)
class Witness:
    name: str
    cab: str
    object_id: int
    value_at: int
    body_shape: str
    sibling_sha: str
    crc_at: int

    @property
    def path(self):
        return ROOT + "StandaloneWindows64/" + self.name


# Structural witnesses derived from the installed Steam edition, without text payloads.
WITNESSES = {
    "en": Witness("localization-string-tables-english(en)_assets_all.bundle", "CAB-1f1cf189e98f6ae8ce723bac2832f9f7",
                  -8135512276705472570, 88, "b514b685f70070200aa0bcb2facb98b0f3127ccd834fd6def36fa8abe9c1954d",
                  "6502ea3c6b85853cb5d6fcd10f975038e3c1704ac805474cdbfa05f2939427c3", 3167),
    "ja": Witness("localization-string-tables-japanese(ja)_assets_all.bundle", "CAB-3635262029f573d5ca959fcd336d5c53",
                  5660973902192791772, 88, "5ebc5bb5a428dc6a8beadb32e46baf2ba6e910eeb7ff018eef0989081630a8c0",
                  "8ee35acd7d928f0b7ad360827f8275a4e19e0656a1b67e8412302ea6f8886760", 3507),
    "zh-Hans": Witness("localization-string-tables-chinese(simplified)(zh-hans)_assets_all.bundle", "CAB-7db95144fb3b9880d8821372e22c254f",
                       -4682352883790627165, 96, "f7be1efe7a5203e7813c40d29c0453d6b1c2ff99da616fc6e340447bd01fbb24",
                       "4acd6709f5ce8bb04625e8a793b2a9714c224cb650b3d36ea18cce2d2b9b17cb", 2455),
    "zh-Hant": Witness("localization-string-tables-chinese(traditional)(zh-hant)_assets_all.bundle", "CAB-304ac81821739ff0ae1d821911d7e129",
                       -5512342624921279131, 96, "9050c48d0f4b02a490a7323e372247c56a75e3c8da69c4a02f41bf00731684be",
                       "4d626ac0cd6d6ec258d8ec538ac4caaf6abf19df6f55026cfa466c2d3c2d44a3", 2829),
}
CATALOG_SHAPES = {
    "en": "a46116d2a881a473922cdc0781003929565a10cb42111c44197f74efd831f919",
    "ja": "a04ab13b198b7e5f0bd8471fe207dcd4aa887d9866937a8481c29d5dcb7cee47",
    "zh-Hans": "dfda0a4da722b621c1fd4bfe14cbcd2b86008ec01c152e41b232327233bd7d20",
    "zh-Hant": "8a5a57170a57855ce60a07b4443010bfd774c8a89c7758ce7b0edcf0fdfdbefe",
}


def digest(body):
    return sha256(body).hexdigest()


def fail(message):
    raise GameAssetError("menu_title", message)


def validate_text(value):
    if type(value) is not str or not value.strip() or any(ord(c) < 32 or c in "<>\x7f\u2028\u2029" for c in value):
        raise FormatError("literal", "Menu title requires one nonempty plain-text line")
    try:
        raw = value.encode("utf-8")
    except UnicodeError as error:
        raise FormatError("literal", "Menu title requires valid Unicode") from error
    if not 1 <= len(raw) <= MAX_TITLE:
        raise FormatError("limit", "Menu title exceeds its UTF-8 byte limit")
    return raw


class MenuTitleText:
    api_version, version, format_id = 1, "1.0.0", FORMAT

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {"variant": VARIANT}:
            raise FormatError("config", "Select the exact Mermaid menu title projection")

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 1 <= len(raw) <= MAX_TITLE:
            raise FormatError("limit", "Menu title projection exceeds its byte limit")
        try:
            value = raw.decode("utf-8")
        except UnicodeError as error:
            raise FormatError("literal", "Menu title projection requires UTF-8") from error
        validate_text(value)
        return Document(FORMAT, raw, (Unit(KEY, value),), None)

    def render(self, document, replacements, config):
        if type(document) is not Document or document != self.parse(document.raw, config) or document.state is not None:
            raise FormatError("snapshot", "Expected the original menu title projection")
        if not isinstance(replacements, Mapping) or set(replacements) - {KEY}:
            raise FormatError("unknown_key", "Unknown menu title string identifier")
        return validate_text(replacements[KEY]) if KEY in replacements else document.raw


@dataclass(frozen=True)
class NativeTable:
    bundle_index: ArchiveIndex
    cab_body: bytes
    serialized_index: ArchiveIndex
    key: str
    raw: bytes
    value: bytes
    past: int


def read_snapshot(stream, cap):
    size = _size(stream)
    stream.seek(0)
    raw = stream.read(size) if 1 <= size <= cap else None
    if type(raw) is not bytes or len(raw) != size or _size(stream) != size:
        fail("Native file changed or exceeded its size bound")
    return raw


class MenuTitlePackage:
    api_version, version, can_write = 2, "1.0.0", True
    codec_id = "vn_unity_container:mermaid-menu-title-package"

    def __init__(self, cancellation=None):
        self.cancellation = cancellation
        self.bundle = PlainUnityFSArchiveCodec(cancellation)
        self.serialized = SerializedArchiveCodec(cancellation)

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {"variant", "locale"}
                or config["variant"] != VARIANT or type(config["locale"]) is not str
                or config["locale"] not in WITNESSES):
            fail("Select a qualified Mermaid menu title locale")

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale != config["locale"]:
            fail("Menu title bundle must match the workspace source locale")

    def parse_native(self, raw, witness):
        stream, cab = BytesIO(raw), BytesIO()
        bundle_index = self.bundle.inspect(stream, BUNDLE_CONFIG)
        if len(bundle_index.members) != 1 or bundle_index.members[0].name != witness.cab:
            fail("Native UnityFS CAB identity differs")
        self.bundle.read_member(stream, bundle_index, bundle_index.members[0].key, cab, BUNDLE_CONFIG)
        index = self.serialized.inspect(cab, SERIALIZED_CONFIG)
        records = {(m.state.path_id, m.state.class_id): m for m in index.members}
        if len(index.members) != 2 or set(records) != {(1, 142), (witness.object_id, 114)}:
            fail("Native menu bundle object graph differs")
        sibling, table = records[1, 142], records[witness.object_id, 114]
        data, other = BytesIO(), BytesIO()
        self.serialized.read_member(cab, index, table.key, data, SERIALIZED_CONFIG)
        self.serialized.read_member(cab, index, sibling.key, other, SERIALIZED_CONFIG)
        body = data.getvalue()
        at = witness.value_at
        if len(body) < at + 4 or digest(other.getvalue()) != witness.sibling_sha:
            fail("Native menu table or sibling data differs")
        size = unpack_from("<I", body, at)[0]
        end = at + 4 + size
        past = end + (-size % 4)
        if (not 1 <= size <= MAX_TITLE or past > len(body) or any(body[end:past])
                or digest(body[:at] + body[past:]) != witness.body_shape):
            fail("Native menu table bytes differ outside the localized value")
        value = body[at+4:end]
        MenuTitleText().parse(value, {"variant": VARIANT})
        return NativeTable(bundle_index, cab.getvalue(), index, table.key, body, value, past)

    def catalogue(self, raw, native_hash, locale):
        if fingerprint(raw) != native_hash:
            fail("Native catalogue fingerprint differs from its content")
        witness = WITNESSES[locale]
        target = Catalog(raw).target(witness.path)
        if (target.crc_offset, target.size_offset) != (witness.crc_at, witness.crc_at+4):
            fail("Native menu catalogue request options moved")
        if digest(raw[:target.crc_offset] + bytes(8) + raw[target.size_offset+4:]) != CATALOG_SHAPES[locale]:
            fail("The catalogue differs outside localized bundle request fields")
        return target

    def snapshot(self, sources, config, context):
        self.validate_context(config, context=context)
        witness = WITNESSES[config["locale"]]
        limits = {witness.path: 128 * 1024, CATALOG: 64 * 1024, HASH: 32, SETTINGS: 128 * 1024}
        if not isinstance(sources, Mapping) or set(sources) != set(limits):
            fail("Supply the selected bundle, catalogue, fingerprint and settings")
        streams = tuple(sources.values())
        if any(_aliases(a, b) for i, a in enumerate(streams) for b in streams[i+1:]):
            fail("Native menu sources must be distinct")
        inputs = {name: read_snapshot(sources[name], cap) for name, cap in limits.items()}
        if digest(inputs[SETTINGS]) != SETTINGS_SHA:
            fail("Native Addressables loader settings differ")
        target = self.catalogue(inputs[CATALOG], inputs[HASH], config["locale"])
        bundle = inputs[witness.path]
        if target.size != len(bundle) or not target.crc or target.crc != uncompressed_crc32(
            BytesIO(bundle), cancellation=self.cancellation
        ):
            fail("Native menu bundle size or CRC differs from its catalogue")
        native = self.parse_native(bundle, witness)
        member = ArchiveMember(KEY, "main-menu-title.txt", len(native.value))
        return ArchiveIndex(self.codec_id, (member,), tuple((name, digest(value)) for name, value in inputs.items())), inputs, native, target

    def inspect(self, sources, config, *, context):
        return self.snapshot(sources, config, context)[0]

    def checked(self, sources, index, config, context):
        fresh, inputs, native, target = self.snapshot(sources, config, context)
        if type(index) is not ArchiveIndex or not same(index, fresh):
            fail("Native menu source or projection changed")
        return inputs, native, target

    def read_member(self, sources, index, key, output, config, *, context):
        _, native, _ = self.checked(sources, index, config, context)
        if key != KEY or any(_aliases(output, source) for source in sources.values()):
            fail("Select the native menu title and a distinct output stream")
        _write(output, native.value)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        inputs, native, target = self.checked(sources, index, config, context)
        if not isinstance(replacements, Mapping) or set(replacements) - {KEY}:
            fail("Only the native menu title accepts a replacement")
        if not isinstance(outputs, Mapping) or set(outputs) != set(inputs):
            fail("Export every file in the menu title source group")
        sink = tuple(outputs.values())
        occupied = tuple(sources.values()) + tuple(replacements.values())
        if any(_size(a) or a.tell() or any(_aliases(a, b) for b in (*occupied, *sink[i+1:]))
               for i, a in enumerate(sink)):
            fail("Native menu outputs must be distinct empty streams")
        if KEY in replacements:
            value = read_snapshot(replacements[KEY], MAX_TITLE)
            MenuTitleText().parse(value, {"variant": VARIANT})
            if value != native.value:
                witness = WITNESSES[config["locale"]]
                raw = native.raw[:witness.value_at] + pack("<I", len(value)) + value + bytes(-len(value) % 4) + native.raw[native.past:]
                cab, output = BytesIO(), BytesIO()
                self.serialized.rebuild(BytesIO(native.cab_body), native.serialized_index,
                                        {native.key: BytesIO(raw)}, cab, SERIALIZED_CONFIG)
                self.bundle.rebuild(BytesIO(inputs[witness.path]), native.bundle_index,
                                    {native.bundle_index.members[0].key: cab}, output, BUNDLE_CONFIG)
                new_bundle = output.getvalue()
                check = self.parse_native(new_bundle, witness)
                if check.raw != raw or check.value != value:
                    fail("Rebuilt Unity table did not preserve the selected native structure")
                catalog = bytearray(inputs[CATALOG])
                crc = uncompressed_crc32(BytesIO(new_bundle), cancellation=self.cancellation)
                if not crc:
                    fail("Rebuilt Unity bundle requires a nonzero verification CRC")
                pack_into("<I", catalog, target.crc_offset, crc)
                pack_into("<I", catalog, target.size_offset, len(new_bundle))
                inputs[witness.path] = new_bundle
                inputs[CATALOG] = bytes(catalog)
                inputs[HASH] = fingerprint(inputs[CATALOG])
                self.catalogue(inputs[CATALOG], inputs[HASH], config["locale"])
        for name, value in inputs.items():
            _write(outputs[name], value)
