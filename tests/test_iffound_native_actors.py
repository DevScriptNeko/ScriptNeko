# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic speaker references and extraction safety; no game assets."""

from contextlib import nullcontext
from io import BytesIO
from struct import pack
from types import SimpleNamespace

import pytest

from plugins.vn_unity_container.iffound_actor_facts import scene_links
from plugins.vn_unity_container.iffound_native_actors import IfFoundNativeActors, Entry
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from tests.test_rewrite_unity_serialized import fixture


def string(value):
    raw = value.encode("utf8")
    return pack("<I", len(raw)) + raw + b"\0" * (-len(raw) % 4)


def pointer(file, path):
    return pack("<iq", file, path)


def head(script):
    return b"\0" * 16 + pointer(1, script) + string("Owned test object")


def said(actor):
    return (
        head(909)
        + pack("<i", 0)
        + string("")
        + pack("<i", 0)
        + string("Owned example")
        + string("")
        + pointer(0, actor)
        + pointer(0, 0) * 2
        + b"\1\0\0\0"
        + pack("<i", 0)
        + b"\0" * 12
        + pointer(0, 0)
    )


def local(target, row):
    return head(884) + pack("<q", 100) + pointer(0, target) + pack("<i", row)


def test_native_actor_references_exclude_external_or_unassigned_rows():
    raw, _, _ = fixture(
        [
            (10, 114, head(140) + string("Ari") + b"opaque presentation"),
            (11, 114, head(140) + string("Bo") + b"opaque presentation"),
            (20, 114, said(10)),
            (21, 114, said(11)),
            (22, 114, said(999)),
            (30, 114, local(20, 3)),
            (31, 114, local(21, 3)),
            (32, 114, local(20, 4)),
            (33, 114, local(22, 5)),
            (34, 114, local(20, -1)),
        ],
        version=21,
        unity_version="2019.3.13f1",
    )
    # Ambiguous evidence remains a set, never silently chooses an actor.
    assert dict(scene_links(BytesIO(raw))) == {3: {"Ari", "Bo"}, 4: {"Ari"}}


def test_image_extraction_cannot_write_into_an_actor_source(monkeypatch):
    codec = IfFoundNativeActors()
    index = ArchiveIndex(
        codec.codec_id,
        (ArchiveMember("image", "image", 3, Entry(0, "native")),),
        SimpleNamespace(groups=(None,)),
    )
    monkeypatch.setattr(codec, "checked", lambda *args: index)
    monkeypatch.setattr(
        codec,
        "params",
        lambda *args: (({"asset_file": "asset", "resource_files": ()},), (), None),
    )
    actor = BytesIO(b"owned actor")
    sources = {"asset": BytesIO(b"asset"), "actor": actor}

    def read_members(sources, index, keys, opened, config, *, context):
        with opened(keys[0]) as out:
            out.write(b"bad")

    monkeypatch.setattr(codec.writer, "read_members", read_members)
    with pytest.raises(GameAssetError):
        codec.read_members(
            sources, index, ("image",), lambda key: nullcontext(actor), {}, context=None
        )
    assert actor.getvalue() == b"owned actor"
