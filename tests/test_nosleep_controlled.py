# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
import pytest
from plugins.vn_nosleep_msgpack.nosleep_controlled import (
    NoSleepControlledMap,
    NoSleepControlledText,
    NoSleepControlledPackage,
    MAP_CONFIG,
    TEXT_CONFIG,
    PACKAGE_VARIANT,
)
from plugins.vn_nosleep_msgpack.linked_package import ASSETS, CODE, META
from plugins.vn_nosleep_msgpack.linked_text import projection
from plugins.vn_nosleep_msgpack.format import NoSleepTextFormat, LINES_VARIANT
from tests.test_nosleep_linked_text import packed, synthetic_talk
from scriptneko.sdk import FormatError, NativePackageContext


def test_additive_map_keeps_legacy_selection_and_ordered_private_tokens():
    native = packed(
        {"001_001": "Own [tag] %s \ue001<color>x</color>\nnext", "opaque": "unchanged"}
    )
    assert not NoSleepTextFormat().parse(native, {"variant": LINES_VARIANT}).units
    codec = NoSleepControlledMap()
    document = codec.parse(native, MAP_CONFIG)
    assert document.format_id == codec.format_id and len(document.units) == 1
    assert codec.render(document, {}, MAP_CONFIG) == native
    key = document.units[0].key
    target = "Translated [tag] %s \ue001<color>word</color>\nnew"
    output = codec.render(document, {key: target}, MAP_CONFIG)
    assert codec.parse(output, MAP_CONFIG).units[0].source == target
    for unsafe in (
        target.replace("\ue001", "\ue002"),
        target.replace("%s \ue001", "\ue001 %s"),
        target.replace("[tag]", "[new]"),
        target.replace("\n", " "),
    ):
        with pytest.raises(FormatError):
            codec.render(document, {key: unsafe}, MAP_CONFIG)


def test_controlled_linked_projection_preserves_native_actor():
    text = NoSleepControlledText()
    raw = projection(packed({"001_001": "Own %s \ue001"}), {"001_001": "Ari"})
    document = text.parse(raw, TEXT_CONFIG)
    output = text.render(
        document, {document.units[0].key: "New %s \ue001"}, TEXT_CONFIG
    )
    (unit,) = text.parse(output, TEXT_CONFIG).units
    assert (unit.source, unit.speaker) == ("New %s \ue001", "Ari")


def test_controlled_v47_package_keeps_native_code_and_metadata(monkeypatch):
    monkeypatch.setattr(
        "plugins.vn_nosleep_msgpack.linked_package.actors", lambda raw: {4: "Ari"}
    )
    name, code = ASSETS + "Text/en/Scene", CODE + "Scene.code"
    sources = {
        name: BytesIO(packed({"001_001": "Own %s"})),
        code: BytesIO(synthetic_talk()),
        META: BytesIO(b"Owned metadata"),
    }
    package = NoSleepControlledPackage()
    cfg = dict(variant=PACKAGE_VARIANT, language="en")
    context = NativePackageContext("en", "pl")
    index = package.inspect(sources, cfg, context=context)
    assert index.codec_id == package.codec_id
    projected = BytesIO()
    package.read_member(
        sources, index, index.members[0].key, projected, cfg, context=context
    )
    text = NoSleepControlledText()
    document = text.parse(projected.getvalue(), TEXT_CONFIG)
    changed = text.render(document, {document.units[0].key: "New %s"}, TEXT_CONFIG)
    outputs = {name: BytesIO() for name in sources}
    package.rebuild(
        sources,
        index,
        {index.members[0].key: BytesIO(changed)},
        outputs,
        cfg,
        context=context,
    )
    assert outputs[code].getvalue() == sources[code].getvalue()
    assert outputs[META].getvalue() == sources[META].getvalue()
    fresh = package.inspect(outputs, cfg, context=context)
    body = BytesIO()
    package.read_member(
        outputs, fresh, fresh.members[0].key, body, cfg, context=context
    )
    (unit,) = text.parse(body.getvalue(), TEXT_CONFIG).units
    assert (unit.source, unit.speaker) == ("New %s", "Ari")
