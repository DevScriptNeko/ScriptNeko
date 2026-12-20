"""Owned complete native package fixtures, not game assets."""

from contextlib import nullcontext
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
import pytest

from plugins.vn_oneshot_po import complete_package as package
from plugins.vn_oneshot_po import complete_text as text
from scriptneko.sdk import (
    Cancellation,
    PluginError,
    GameAssetError,
    NativePackageContext,
    RasterImageCodec,
)
from scriptneko.game_assets.raster import encode_rgba_png

DATA = ("Data/Owned.rxdata",)
FACES = ("Graphics/Faces/owned_face.png", "Graphics/Faces/second.png")
CONFIG = {
    "variant": package.VARIANT,
    "data_files": list(DATA),
    "face_files": list(FACES),
}
CONTEXT = NativePackageContext("en", "pl")


@pytest.fixture
def native(monkeypatch):
    def config_names(config):
        if config != CONFIG:
            raise GameAssetError("config", "Owned config changed")
        return DATA, FACES

    monkeypatch.setattr(package, "config_names", config_names)
    monkeypatch.setattr(
        package, "PINNED", {"owned.exe": sha256(b"owned loader").hexdigest()}
    )
    raw = {
        "owned.exe": b"owned loader",
        DATA[0]: b"\4\10[\0",
        "Languages/language_fonts.ini": b"en=owned-font\n",
        "Languages/es.po": b'#: owned\nmsgid "@owned_face Owned first.\\\\@second Owned second."\nmsgstr ""\n\n',
        "Languages/en.po": b'msgid "NAME_SWEARS"\nmsgstr "owned metadata"\n\n',
        FACES[0]: encode_rgba_png(2, 2, bytes([2, 4, 8, 255]) * 4),
        FACES[1]: encode_rgba_png(2, 2, bytes([8, 4, 2, 255]) * 4),
    }
    return raw


def streams(raw):
    return {n: BytesIO(v) for n, v in raw.items()}


def test_native_complete_noop_all_targets_and_fresh_slot(native):
    codec = package.CompleteEnglishSlot()
    sources = streams(native)
    index = codec.inspect(sources, CONFIG, context=CONTEXT)
    outputs = streams({n: b"" for n in native})
    codec.rebuild(sources, index, {}, outputs, CONFIG, context=CONTEXT)
    assert {n: s.getvalue() for n, s in outputs.items()} == native
    out = BytesIO()
    codec.read_member(sources, index, "view", out, CONFIG, context=CONTEXT)
    adapter = text.CompleteEnglishProjection()
    doc = adapter.parse(out.getvalue(), text.CONFIG)
    assert [u.speaker for u in doc.units] == ["owned_face", "second"]
    changed = adapter.render(
        doc,
        {u.key: u.source.replace("Owned", "Translated 🐈") for u in doc.units},
        text.CONFIG,
    )
    outputs = streams({n: b"" for n in native})
    codec.rebuild(
        sources, index, {"view": BytesIO(changed)}, outputs, CONFIG, context=CONTEXT
    )
    result = {n: s.getvalue() for n, s in outputs.items()}
    assert all(result[n] == native[n] for n in native if n != "Languages/en.po")
    assert result["Languages/en.po"].startswith(native["Languages/en.po"])
    fresh = streams(result)
    freshindex = codec.inspect(fresh, CONFIG, context=CONTEXT)
    freshout = BytesIO()
    codec.read_member(fresh, freshindex, "view", freshout, CONFIG, context=CONTEXT)
    assert freshout.getvalue() == changed


def test_projection_cache_fresh_sources_context_and_returned_snapshot(
    native, monkeypatch
):
    calls = []
    original = package.project

    def project(*args):
        calls.append(1)
        return original(*args)

    monkeypatch.setattr(package, "project", project)
    codec = package.CompleteEnglishSlot()
    sources = streams(native)
    a = codec.inspect(sources, CONFIG, context=CONTEXT)
    b = codec.inspect(sources, CONFIG, context=CONTEXT)
    assert len(calls) == 1 and a is not b and a.state is not b.state
    object.__setattr__(a, "members", ())
    assert codec.inspect(sources, CONFIG, context=CONTEXT).members == b.members
    sources["Languages/en.po"] = BytesIO(
        native["Languages/en.po"] + b"# changed metadata\n"
    )
    codec.inspect(sources, CONFIG, context=CONTEXT)
    assert len(calls) == 2
    codec.inspect(sources, CONFIG, context=NativePackageContext("en", "de"))
    assert len(calls) == 3
    monkeypatch.setattr(package, "CACHE_CAP", 1)
    codec.cache = None
    codec.inspect(sources, CONFIG, context=CONTEXT)
    codec.inspect(sources, CONFIG, context=CONTEXT)
    assert len(calls) == 5 and codec.cache is None


def test_batch_order_non_nested_selection_and_snapshot_guard(native):
    codec = package.CompleteEnglishSlot()
    sources = streams(native)
    index = codec.inspect(sources, CONFIG, context=CONTEXT)
    keys = [FACES[1], "view", FACES[0]]
    opened = []
    result = {}

    def output(key):
        opened.append(key)
        result[key] = BytesIO()
        if len(opened) == 1:
            keys.clear()
        return nullcontext(result[key])

    codec.read_members(sources, index, keys, output, CONFIG, context=CONTEXT)
    assert opened == [FACES[1], "view", FACES[0]]
    assert result[FACES[0]].getvalue() == native[FACES[0]]

    def mutate(key):
        object.__setattr__(index, "members", ())
        return nullcontext(BytesIO())

    with pytest.raises(GameAssetError):
        codec.read_members(sources, index, ["view"], mutate, CONFIG, context=CONTEXT)


def test_batch_reentrancy_original_mutation_and_output_alias(native):
    codec = package.CompleteEnglishSlot()
    sources = streams(native)
    index = codec.inspect(sources, CONFIG, context=CONTEXT)

    def recursive(key):
        codec.read_member(sources, index, "view", BytesIO(), CONFIG, context=CONTEXT)
        return nullcontext(BytesIO())

    with pytest.raises(GameAssetError):
        codec.read_members(sources, index, ["view"], recursive, CONFIG, context=CONTEXT)
    with pytest.raises(GameAssetError):
        codec.read_member(
            sources, index, "view", sources["Languages/en.po"], CONFIG, context=CONTEXT
        )

    def mutate(key):
        sources["Languages/en.po"].seek(0)
        sources["Languages/en.po"].write(b"X")
        return nullcontext(BytesIO())

    with pytest.raises(GameAssetError):
        codec.read_members(sources, index, ["view"], mutate, CONFIG, context=CONTEXT)


def test_hidden_projection_fields_and_portrait_geometry_are_frozen(native):
    codec = package.CompleteEnglishSlot()
    sources = streams(native)
    index = codec.inspect(sources, CONFIG, context=CONTEXT)
    out = BytesIO()
    codec.read_member(sources, index, "view", out, CONFIG, context=CONTEXT)
    data = json.loads(out.getvalue())
    data["rows"][0][4][1] = None
    altered = text.encode(data["rows"])
    outputs = streams({n: b"" for n in native})
    with pytest.raises(GameAssetError):
        codec.rebuild(
            sources, index, {"view": BytesIO(altered)}, outputs, CONFIG, context=CONTEXT
        )
    bad = encode_rgba_png(1, 1, bytes([1, 2, 3, 255]))
    outputs = streams({n: b"" for n in native})
    with pytest.raises(GameAssetError):
        codec.rebuild(
            sources, index, {FACES[0]: BytesIO(bad)}, outputs, CONFIG, context=CONTEXT
        )
    imagecodec = RasterImageCodec("resource_loose_raster:raster")
    image = imagecodec.decode(native[FACES[0]], {"format": "png"})
    painted = imagecodec.encode(
        image,
        {image.frames[0].frame_id: encode_rgba_png(2, 2, bytes([9, 7, 5, 255]) * 4)},
        {"format": "png"},
    )
    outputs = streams({n: b"" for n in native})
    codec.rebuild(
        sources, index, {FACES[0]: BytesIO(painted)}, outputs, CONFIG, context=CONTEXT
    )
    assert outputs[FACES[0]].getvalue() == painted
    assert outputs[FACES[1]].getvalue() == native[FACES[1]]


def test_batch_invalid_keys_cancellation_and_reused_output_rejected(native):
    codec = package.CompleteEnglishSlot()
    sources = streams(native)
    index = codec.inspect(sources, CONFIG, context=CONTEXT)
    for keys in [(["bad"],), ("view", "view"), ("missing",)]:
        with pytest.raises(GameAssetError):
            codec.read_members(
                sources,
                index,
                keys,
                lambda key: nullcontext(BytesIO()),
                CONFIG,
                context=CONTEXT,
            )
    output = BytesIO()
    with pytest.raises(GameAssetError):
        codec.read_members(
            sources,
            index,
            ["view", FACES[0]],
            lambda key: nullcontext(output),
            CONFIG,
            context=CONTEXT,
        )
    codec.cancellation = Cancellation(lambda: True)
    codec.io.cancellation = codec.cancellation
    with pytest.raises(PluginError):
        codec.read_member(sources, index, "view", BytesIO(), CONFIG, context=CONTEXT)
