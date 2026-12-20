"""Owned full native graph fixture: real UnityFS/Texture2D/CRC, no game assets."""

from pathlib import Path
from io import BytesIO
from hashlib import sha256
from contextlib import nullcontext
from dataclasses import replace
from struct import pack
import base64, json, threading
import pytest
from tests.test_rewrite_unity_serialized import fixture as serialized
from tests.test_rewrite_unityfs import fixture as bundle
from tests.test_somnium2_rgba_image import fixture as texture
from test_please_happy_catalog import fixture as catalog_fixture, A, B
from test_investigations_catalog import option
from plugins.vn_unity_container.please_happy_package import (
    PleaseHappyNativePackage,
    CONFIG,
)
from plugins.vn_unity_container.please_happy_group import PleaseHappyGroup
from plugins.vn_unity_container.please_happy_graphics import (
    PleaseHappyStorage,
    PleaseHappyRgbaImage,
    UNITY,
)
from plugins.vn_unity_container.please_happy_catalog import (
    make_template,
    PleaseHappyCatalog,
)
from scriptneko.sdk import (
    GameAssetError,
    NativePackageContext,
    decode_png_rgba,
    encode_rgba_png,
)

CTX = NativePackageContext("en", "pl")


class OwnedGraph(PleaseHappyNativePackage):
    def __init__(self):
        self.cancellation = None
        raw = {}
        groups = []
        crcs = {}
        for name, formats in [(A, (10, 12)), (B, (12,))]:
            cab, _, _ = serialized(
                [
                    (i + 1, 28, texture(fmt, tail=bytes(16)))
                    for i, fmt in enumerate(formats)
                ],
                version=22,
                unity_version=UNITY,
            )
            body = bundle(
                [("CAB-owned", cab), ("opaque", b"Owned immutable bytes")],
                format_version=8,
                engine=UNITY,
                metadata_method=3,
                block_method=0,
                extra_flags=0x200,
                node_flags={0: 4, 1: 0},
                chunk_size=4096,
            )
            codec = PleaseHappyStorage()
            source = BytesIO(body)
            index = codec.inspect(source)
            crcs[name] = codec.virtual_crc32(source, index)
            path = "owned/" + name
            raw[path] = body
            groups.append(
                {
                    "source": path,
                    "images": len(formats),
                    "script": False,
                    "original_crc": crcs[name],
                    "original_sha256": sha256(body).hexdigest(),
                }
            )
        catalog = json.loads(catalog_fixture())
        first = option("owned-a", crcs[A], len(raw["owned/" + A]))
        second = option("owned-b", crcs[B], len(raw["owned/" + B]))
        catalog["m_ExtraDataString"] = base64.b64encode(first + second).decode()
        catalog["m_EntryDataString"] = base64.b64encode(
            pack("<i", 3)
            + pack("<7i", 0, 0, -1, 0, 0, 0, 0)
            + pack("<7i", 1, 0, -1, 0, len(first), 0, 0)
            + pack("<7i", 2, 1, -1, 0, -1, 0, 0)
        ).decode()
        raw["owned.catalog"] = json.dumps(catalog).encode()
        raw["owned.loader"] = b"Owned native loader reference"
        self.scope = {
            "catalog_template": make_template(raw["owned.catalog"], [A, B]),
            "root_ui": {"managed": [], "initial": []},
        }
        self.groups = tuple(groups)
        self.readonly = (("owned.loader", sha256(raw["owned.loader"]).hexdigest()),)
        self.catalog_file = "owned.catalog"
        self.names = tuple(sorted(raw))
        self.children = tuple(
            PleaseHappyGroup(g, self.scope["root_ui"]) for g in groups
        )
        self.active = threading.local()
        self.crc_cache = {}
        self.raw = raw


def native():
    codec = OwnedGraph()
    sources = {n: BytesIO(v) for n, v in codec.raw.items()}
    index = codec.inspect(sources, CONFIG, context=CTX)
    return codec, sources, index


def test_graph_noop_and_native_arbitrary_image_edit_maintains_enabled_crc():
    codec, sources, index = native()
    outputs = {n: BytesIO() for n in sources}
    codec.rebuild(sources, index, {}, outputs, CONFIG, context=CTX)
    assert {n: s.getvalue() for n, s in outputs.items()} == codec.raw
    key = index.members[0].key
    raw = BytesIO()
    codec.read_member(sources, index, key, raw, CONFIG, context=CTX)
    image = PleaseHappyRgbaImage()
    doc = image.decode(raw.getvalue(), image.image_config())
    f = doc.frames[0]
    pixels = bytes([173, 91, 37, 79]) * (f.width * f.height)
    changed = image.encode(
        doc,
        {f.frame_id: encode_rgba_png(f.width, f.height, pixels)},
        image.image_config(),
    )
    outputs = {n: BytesIO() for n in sources}
    codec.rebuild(sources, index, {key: BytesIO(changed)}, outputs, CONFIG, context=CTX)
    fresh = codec.inspect(outputs, CONFIG, context=CTX)
    reloaded = BytesIO()
    codec.read_member(outputs, fresh, key, reloaded, CONFIG, context=CTX)
    assert (
        decode_png_rgba(
            image.decode(reloaded.getvalue(), image.image_config()).frames[0].png
        )[2]
        == pixels
    )
    assert outputs["owned/" + B].getvalue() == codec.raw["owned/" + B]
    assert outputs["owned.loader"].getvalue() == codec.raw["owned.loader"]
    before = PleaseHappyCatalog(
        codec.raw["owned.catalog"], codec.scope["catalog_template"]
    )
    after = PleaseHappyCatalog(
        outputs["owned.catalog"].getvalue(), codec.scope["catalog_template"]
    )
    assert (
        after.active[A]["options"]["m_Crc"] > 0
        and after.active[A]["options"]["m_Crc"] != before.active[A]["options"]["m_Crc"]
    )
    assert after.active[A]["options"]["m_Hash"] == before.active[A]["options"]["m_Hash"]
    assert after.active[B]["options"] == before.active[B]["options"]


def test_ordered_cross_group_batch_and_source_alias_rejected_before_write():
    codec, sources, index = native()
    keys = [index.members[0].key, index.members[2].key, index.members[1].key]
    seen = []
    data = {}

    def opened(key):
        seen.append(key)
        data[key] = BytesIO()
        return nullcontext(data[key])

    codec.read_members(sources, index, keys, opened, CONFIG, context=CTX)
    assert seen == keys
    original = sources["owned/" + B].getvalue()
    with pytest.raises(GameAssetError):
        codec.read_member(
            sources, index, keys[0], sources["owned/" + B], CONFIG, context=CTX
        )
    assert sources["owned/" + B].getvalue() == original


def test_snapshots_context_loader_crcs_and_source_mutations_are_enforced():
    codec, sources, index = native()
    with pytest.raises(GameAssetError):
        codec.read_member(
            sources,
            replace(index, state=None),
            index.members[0].key,
            BytesIO(),
            CONFIG,
            context=CTX,
        )
    with pytest.raises(GameAssetError):
        codec.inspect(sources, CONFIG, context=NativePackageContext("ja", "en"))
    with pytest.raises(GameAssetError):
        codec.checked(sources, index, CONFIG, NativePackageContext("en", "de"))
    sources["owned.loader"] = BytesIO(b"Wrong native loader")
    with pytest.raises(GameAssetError):
        codec.inspect(sources, CONFIG, context=CTX)
    codec, sources, index = native()

    def mutate(key):
        value = bytearray(sources["owned/" + B].getvalue())
        value[-1] ^= 1
        sources["owned/" + B].seek(0)
        sources["owned/" + B].write(value)
        return nullcontext(BytesIO())

    with pytest.raises(GameAssetError):
        codec.read_members(
            sources, index, [index.members[0].key], mutate, CONFIG, context=CTX
        )


def test_public_scope_has_every_reviewed_unique_native_source_and_image():
    codec = PleaseHappyNativePackage()
    assert len(codec.names) == 477
    assert len(codec.groups) == 466
    assert (
        len(set(codec.names)) == 477 and sum(g["images"] for g in codec.groups) == 2946
    )


def test_normal_sdk_package_batch_strips_provider_state_and_preserves_order():
    from scriptneko.game_assets import GameAssetRegistry

    codec, sources, _ = native()
    assets = GameAssetRegistry()
    assets.register_package_codec(codec)
    index = assets.inspect_package(codec.codec_id, sources, CONFIG, context=CTX)
    keys = tuple(m.key for m in reversed(index.members))
    seen = []

    def consume(member, raw):
        assert member.state is None
        assert len(raw) == index.member(member.key).size
        seen.append(member.key)

    assets.read_package_members(
        codec.codec_id, sources, index, keys, consume, CONFIG, context=CTX
    )
    assert seen == list(keys)
