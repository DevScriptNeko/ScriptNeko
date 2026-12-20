# SPDX-License-Identifier: GPL-3.0-only
"""Owned native field fixtures; no installed game resources."""

from contextlib import nullcontext
from io import BytesIO
import json
from struct import pack, pack_into
from zlib import crc32
import pytest
from plugins.vn_unity_container.nosleep_builtin import *
from plugins.vn_unity_container.nosleep_complete import NoSleepAllRaw, UNITY
from plugins.vn_unity_container.circus_storage import pack as compress
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.sdk import (
    GameAssetError,
    NativePackageContext,
    decode_png_rgba,
    encode_rgba_png,
)
from tests.test_rewrite_unity_serialized import fixture
from tests.test_nosleep_complete_graphics import texture

NAME = (
    ROOT
    + "StandaloneWindows64/"
    + "1" * 32
    + "_unitybuiltinassets_"
    + "2" * 32
    + ".bundle"
)
CFG = dict(variant=VARIANT, bundle_file=NAME)
CTX = NativePackageContext("en", "pl")


def owned():
    cab, _, _ = fixture(
        [(1, 28, texture(4)), (2, 28, texture(4)), (3, 49, b"Owned opaque data")],
        version=22,
        unity_version=UNITY,
    )
    node = b"CAB-" + b"1" * 32
    metadata = bytes(16) + pack(">I", 1) + pack(">IIH", len(cab), len(cab), 0)
    metadata += pack(">I", 1) + pack(">qqI", 0, len(cab), 4) + node + bytes(1)
    encoded = compress(metadata)
    header = b"UnityFS\0" + pack(">I", 8) + b"5.x.x\0" + UNITY.encode() + bytes(1)
    field = len(header)
    header += pack(">QIII", 0, len(encoded), len(metadata), 0x243)
    header += bytes(-len(header) % 16)
    bundle = bytearray(
        header + encoded + bytes(-(len(header) + len(encoded)) % 16) + cab
    )
    pack_into(">Q", bundle, field, len(bundle))
    catalog = bytearray(32)

    def data(raw):
        catalog.extend(bytes(-len(catalog) % 4))
        at = len(catalog)
        catalog.extend(raw)
        return at

    def string(value):
        raw = value.encode("ascii")
        return data(pack("<I", len(raw)) + raw) + 4

    def vector(raw):
        return data(pack("<I", len(raw)) + raw) + 4

    assembly = string("Owned.Assembly")
    classname = string(
        "UnityEngine.ResourceManagement.ResourceProviders.AssetBundleRequestOptions"
    )
    type_id = data(pack("<II", assembly, classname))
    hash_id = data(bytes(16))
    name_id = string("Owned_builtin")
    common = data(pack("<hBBi", 0, 0, 0, 0))
    options = data(pack("<5I", hash_id, name_id, crc32(cab), len(bundle), common))
    typed = data(pack("<II", type_id, options))
    primary = string("Owned key")
    internal = string(
        "{UnityEngine.AddressableAssets.Addressables.RuntimePath}/StandaloneWindows64/"
        + NAME.rsplit("/", 1)[-1]
    )
    provider = string(
        "UnityEngine.ResourceManagement.ResourceProviders.AssetBundleProvider"
    )
    location = data(
        pack("<7I", primary, internal, provider, 0xFFFFFFFF, 0, typed, type_id)
    )
    group = vector(pack("<I", location))
    keys = vector(pack("<II", primary, group))
    pack_into(
        "<8I",
        catalog,
        0,
        0x0DE38942,
        2,
        keys,
        0xFFFFFFFF,
        0xFFFFFFFF,
        0xFFFFFFFF,
        0xFFFFFFFF,
        0xFFFFFFFF,
    )
    settings = dict(
        m_AddressablesVersion="2.3.1",
        m_CatalogLocations=[
            dict(
                m_Dependencies=[],
                m_InternalId="{UnityEngine.AddressableAssets.Addressables.RuntimePath}/catalog.bin",
                m_Provider="UnityEngine.AddressableAssets.ResourceProviders.ContentCatalogProvider",
            )
        ],
    )
    return {
        NAME: bytes(bundle),
        CATALOG: bytes(catalog),
        HASH: fingerprint(bytes(catalog)),
        SETTINGS: json.dumps(settings).encode(),
    }


def test_native_catalogue_crc_fingerprint_and_ordered_sdk_batch():
    raw = owned()
    sources = {n: BytesIO(b) for n, b in raw.items()}
    codec = NoSleepBuiltinPackage()
    index = codec.inspect(sources, CFG, context=CTX)
    assets = GameAssetRegistry()
    assets.register_package_codec(codec)
    seen = []
    keys = tuple(m.key for m in reversed(index.members))
    assets.read_package_members(
        codec.codec_id,
        sources,
        index,
        keys,
        lambda m, b: seen.append(m.key),
        CFG,
        context=CTX,
    )
    assert seen == list(keys)
    output = {n: BytesIO() for n in sources}
    codec.rebuild(sources, index, {}, output, CFG, context=CTX)
    assert {n: f.getvalue() for n, f in output.items()} == raw
    projected = BytesIO()
    codec.read_member(sources, index, keys[0], projected, CFG, context=CTX)
    image = NoSleepAllRaw()
    cfg = dict(variant=image.variant, unity_version=UNITY)
    document = image.decode(projected.getvalue(), cfg)
    frame = document.frames[0]
    w, h, pixels = decode_png_rgba(frame.png)
    changed = bytearray(pixels)
    changed[0] ^= 1
    replacement = image.encode(
        document, {frame.frame_id: encode_rgba_png(w, h, bytes(changed))}, cfg
    )
    output = {n: BytesIO() for n in sources}
    codec.rebuild(
        sources, index, {keys[0]: BytesIO(replacement)}, output, CFG, context=CTX
    )
    fresh = codec.inspect(output, CFG, context=CTX)
    assert fresh.state.crc != index.state.crc
    assert output[HASH].getvalue() == fingerprint(output[CATALOG].getvalue())
    assert output[SETTINGS].getvalue() == raw[SETTINGS]
    assert {n: f.getvalue() for n, f in sources.items()} == raw


def test_crc_mismatch_remote_catalogue_and_output_alias_are_refused():
    raw = owned()
    codec = NoSleepBuiltinPackage()
    wrong = bytearray(raw[CATALOG])
    target = Catalog(bytes(wrong)).target(NAME)
    wrong[target.crc_offset] ^= 1
    source = {
        n: BytesIO(b)
        for n, b in (
            raw | {CATALOG: bytes(wrong), HASH: fingerprint(bytes(wrong))}
        ).items()
    }
    with pytest.raises(GameAssetError, match="CRC"):
        codec.inspect(source, CFG, context=CTX)
    settings = json.loads(raw[SETTINGS])
    settings["m_CatalogLocations"][0]["m_Dependencies"] = ["remote"]
    with pytest.raises(GameAssetError):
        codec.inspect(
            {
                n: BytesIO(b)
                for n, b in (raw | {SETTINGS: json.dumps(settings).encode()}).items()
            },
            CFG,
            context=CTX,
        )
    source = {n: BytesIO(b) for n, b in raw.items()}
    index = codec.inspect(source, CFG, context=CTX)
    shared = BytesIO()
    with pytest.raises(GameAssetError):
        codec.rebuild(source, index, {}, {n: shared for n in source}, CFG, context=CTX)
    assert not shared.getvalue()


def test_catalogue_consumer_cannot_mutate_an_immutable_input():
    raw = owned()
    source = {n: BytesIO(b) for n, b in raw.items()}
    codec = NoSleepBuiltinPackage()
    index = codec.inspect(source, CFG, context=CTX)

    def opened(key):
        source[SETTINGS].seek(0)
        source[SETTINGS].write(b"X")
        return nullcontext(BytesIO())

    with pytest.raises(GameAssetError):
        codec.read_members(
            source, index, (index.members[0].key,), opened, CFG, context=CTX
        )


def test_binary_catalogue_rejects_cycles_and_oversized_key_graphs():
    raw = bytearray(256)
    pack_into("<8I", raw, 0, 0x0DE38942, 2, 0, 0, 0, 0, 0, 0)
    pack_into("<II", raw, 32, 80, 0x40000020)
    pack_into("<I", raw, 76, 4)
    raw[80:84] = b"Own!"
    with pytest.raises(GameAssetError, match="Cyclic"):
        Catalog(bytes(raw)).text(0x40000020, "/")
    raw = bytearray(800048)
    pack_into("<8I", raw, 0, 0x0DE38942, 2, 40, 0, 0, 0, 0, 0)
    pack_into("<I", raw, 36, 800008)
    with pytest.raises(GameAssetError, match="keys"):
        Catalog(bytes(raw)).target(NAME)
