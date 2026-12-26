# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic NekoNovel label declarations and native archive round trips."""
from codecs import BOM_UTF8
from io import BytesIO

import pytest

from plugins.vn_nknoevl.plugin import setup as neko
from plugins.vn_nknoevl_extra.plugin import setup as extra
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.context import NativePackageContext
from scriptneko.game_assets.workspace import create_workspace, export_workspace
from scriptneko.sdk import PluginContext, decode_png_rgba, encode_rgba_png
from scriptneko.vn_auto.scan import scan, validate_plan
from tests.test_rewrite_nknoevl import fixture


def providers(ids):
    assert ids == ("vn_nknoevl", "vn_nknoevl_extra")
    a, f = GameAssetRegistry(), FormatRegistry()
    for pid, setup in zip(ids, (neko, extra), strict=True):
        context = PluginContext(pid)
        setup(context)
        for name, register in (("formats", f.register), ("archive_codecs", a.register_archive_codec),
                               ("image_codecs", a.register_image_codec)):
            for codec in getattr(context, name).values():
                register(codec)
    assert not a.list_profiles()
    return a, f


def text(*lines):
    return BOM_UTF8 + ("\r\n".join(lines) + "\r\n").encode()


TABLE = text("북마크 하늘", "변수트리거 캐릭명 이름.txt 변수트리거", "변수 이름_1 = 0",
             '변수 캐릭명 = "star"', "점프 종료",
             "북마크 하늘1", "변수 이름_1 = 1", "쓰레드 캐릭명페이드아웃",
             "페이드아웃 name_{{캐릭명}} 300", "쓰레드", "쓰레드시작", '변수 캐릭명 = "star"',
             "딜레이 300", "점프 종료",
             "북마크 삭제", "변수트리거 캐릭명 이름.txt 변수트리거", "대사지우기", "점프 종료",
             "북마크 의심", '변수 캐릭명 = "unverified"', "점프 종료")
STORY = text("스크립트 이름.txt 하늘", "대사 Hello {{player}}", "대사잇기 Good morning",
             "스크립트 이름.txt 삭제", "대사 Narration", "스크립트 이름.txt 하늘1",
             "대사 Welcome", "스크립트 이름.txt 의심", "대사 Unknown", "북마크 이동", "대사 Branch")
BOX = text("메세지박스 Continue?")
PAGE = text("라벨 페이지번호 938 658 255 255 255 255 Page one")


def originals(table=TABLE, scene=STORY):
    return {
        "Scripts.nkpack": fixture([("Scripts\\Scene.txt", scene), ("Scripts\\이름.txt", table),
                                  ("Scripts\\Box.txt", BOX), ("Scripts\\Page.txt", PAGE),
                                  ("Scripts\\Ignored.txt", text("메세지박스 {{variable}}"))]),
        "Images.nkpack": fixture([("Images\\Card.png", encode_rgba_png(1, 1, b"\x10\x20\x30\xff")),
                                 ("Images\\Ignored.jpg", b"unqualified JPEG")]),
    }


def test_source_ids_ui_and_png(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    raw = originals()
    for name, data in raw.items():
        (root / name).write_bytes(data)
    result = scan(root, providers, target_locale="pl")
    assert result.profile and result.lines == 8 and result.speaker_lines == 3 and result.images == 1, result.public()
    a, f = providers(validate_plan(result.profile))
    story, = [rule.codec for s in result.profile.sources for rule in s.rules
              if rule.codec.codec_id == "vn_nknoevl:dialogue"]
    assert dict(story.config["actors"]) == {"하늘": "star", "하늘1": "star"}
    doc = f.parse(story.codec_id, STORY, story.config)
    assert [u.speaker for u in doc.units] == ["star", "star", None, "star", None, None]
    streams = {name: BytesIO(data) for name, data in raw.items()}
    w = create_workspace(streams, result.profile, tmp_path / "work", a, f, reserve_bytes=0,
                         context=NativePackageContext("en", "pl"))
    same = export_workspace(w.root, tmp_path / "original", a, f, reserve_bytes=0)
    assert {name: (same.root / name).read_bytes() for name in raw} == raw
    script, = [item["document_path"] for item in w.manifest["assets"]
               if item["kind"] == "dialogue" and (w.root / item["document_path"]).read_bytes() == STORY]
    frame, = [item["frames"][0]["image_path"] for item in w.manifest["assets"] if item["kind"] == "image"]
    changed = f.render(doc, {doc.units[0].key: "Cześć {{player}}"}, story.config)
    pixels = b"\x77\x01\xaa\xff"
    out = export_workspace(w.root, tmp_path / "export", a, f, reserve_bytes=0,
                           document_replacements={script: changed},
                           image_replacements={frame: encode_rgba_png(1, 1, pixels)})
    assets, formats = providers(validate_plan(result.profile))
    members = {}
    for s in result.profile.sources:
        with (out.root / s.name).open("rb") as stream:
            codec = s.archive
            index = assets.inspect(codec.codec_id, stream, codec.config)
            assets.read_members(codec.codec_id, stream, index, [m.key for m in index.members],
                                lambda m, data: members.update({m.name: data}), codec.config)
    read = formats.parse(story.codec_id, members["Scripts/Scene.txt"], story.config)
    assert read.units[0].source == "Cześć {{player}}" and read.units[0].speaker == "star"
    assert read.units[1:] == doc.units[1:]
    assert members["Scripts/이름.txt"] == TABLE and members["Scripts/Box.txt"] == BOX
    assert members["Scripts/Page.txt"] == PAGE and members["Images/Ignored.jpg"] == b"unqualified JPEG"
    assert decode_png_rgba(members["Images/Card.png"]) == (1, 1, pixels)
    assert {name: (root / name).read_bytes() for name in raw} == raw


@pytest.mark.parametrize("table,scene", [
    (TABLE + TABLE[3:], STORY),
    (TABLE, text("메세지박스 No story")),
    (text("북마크 하늘", '변수 캐릭명 = "unknown"', "점프 종료"), STORY),
    (TABLE, STORY.replace(b"\r\n", b"\n")),
])
def test_ambiguous_names_or_ui_alone_cannot_qualify(tmp_path, table, scene):
    for name, data in originals(table, scene).items():
        (tmp_path / name).write_bytes(data)
    assert not scan(tmp_path, providers).profile
