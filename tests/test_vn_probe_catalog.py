# SPDX-License-Identifier: GPL-3.0-only
"""Tests use repository metadata or invented declarations, never a game or its code."""

import json
import re
import tomllib
from collections import Counter

import pytest

from tools import build_vn_probe_catalog as builder


def test_catalog_is_in_source_snapshot_and_python_package():
    root = builder.ROOT
    snapshot = json.loads((root / "source-manifest.json").read_bytes())
    assert builder.CATALOG.relative_to(root).as_posix() in snapshot["files"]
    package = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    assert builder.CATALOG.name in package["tool"]["setuptools"]["package-data"]["scriptneko.vn_auto"]


def _member(codec="vn_mgscript_guard:source", language="ja", **extra):
    return {
        "pattern": "*.txt", "kind": "dialogue",
        "codec": {"codec_id": codec, "config": {"variant": "allowed", "language": language, **extra}},
    }


def _source(*rules, name="private/data.txt"):
    return {
        "name": name, "sha256": "B" * 64,
        "archive": {"codec_id": "vn_mgscript_guard:loose", "config": {"member_name": name}},
        "rules": list(rules),
    }


def _compile(*sources):
    engine = "vn_mgscript_guard"
    declared = {(engine + ":loose", "archive"), (engine + ":source", "dialogue")}
    return builder.compile_catalog(declared, {engine: {"allowed", "unsafe-xor-mode"}}, sources)


def test_compile_is_deterministic_and_does_not_import_providers(tmp_path):
    base = tmp_path / "plugins"
    engine = base / "engines/vn_mgscript_guard"
    game = base / "games/private-title/main"
    engine.mkdir(parents=True)
    game.mkdir(parents=True)
    (engine / "plugin.py").write_text('raise RuntimeError("never import")\nOPTION = "allowed"\n')
    (engine / "plugin.json").write_text(json.dumps({
        "id": engine.name,
        "archive_codecs": ["vn_mgscript_guard:loose"],
        "formats": ["vn_mgscript_guard:source"],
    }))
    sources = [_source(_member(language=lang)) for lang in ("ja", "en", "ja")]
    path = game / "profiles.json"
    path.write_text(json.dumps({"profiles": [{"sources": sources, "id": "secret-profile"}]}))
    actual, _ = builder.build(tmp_path)
    assert actual == _compile(*reversed(sources))[0]
    [row] = actual["archives"]
    assert row["config"] == {} and row["dynamic_member_name"] is True
    assert row["extensions"] == [".txt"]
    assert [member["source_locale"] for member in row["members"]] == ["en", "ja"]
    assert all(text not in builder.pack(actual) for text in
               ("private", "data.txt", "B" * 64, "secret-profile", '"member_name"'))


@pytest.mark.parametrize("extra", [
    {"actor_map": {"a": "test"}}, {"offset": 4}, {"variant": "../bad"},
    {"variant": "unsafe-xor-mode"}, {"variant": "not-a-provider-literal"},
    {"edition": 424242}, {"locale": "en"}, {"exec": "program"},
    {"config_file": "script.dat"}, {"carrier": "launcher.exe"},
    {"compressed": 1}, {"projection_suffixes": [".exe"]}, {"sha256": "b" * 64},
])
def test_unqualified_member_is_only_a_hint(extra):
    result, audit = _compile(_source(_member(**extra)))
    assert not result["archives"] and not result["packages"]
    assert set(result["hints"]) == {".txt"}
    assert all(set(item) == {"kind", "codec_id"} for item in result["hints"][".txt"])
    assert {status for _, _, status, _ in audit} == {"hint-only"}


def test_only_declared_engine_kind_and_nonexecutable_extensions_can_be_used():
    member = _member()
    sources = [
        _source(member, name="program.dll"), _source(member, name="program.exe"),
        _source(member, name="program.js"), _source(member, name="notes"),
        _source(_member(codec="resource_other:text")),
        _source({**member, "kind": "image"}),
        _source({**member, "excludes": ["chapter.txt"]}),
        _source({**member, "pattern": "member*"}),
        _source({**member, "pattern": "*.dll"}),
    ]
    result, _ = _compile(*sources)
    assert not result["archives"] and set(result["hints"]) == {".txt"}
    assert "resource_other" not in builder.pack(result)
    assert builder.suffix("art/*.[Pp][Nn][Gg]") == ".png"
    assert builder.suffix("assets.path/item") == ""
    assert builder.suffix("assets.path/untitled*") is None


def test_dynamic_name_must_correspond_to_input():
    source = _source({**_member(), "pattern": "*"})
    assert _compile(source)[0]["archives"][0]["members"][0]["extensions"] == [".txt"]
    source["archive"]["config"]["member_name"] = "elsewhere.txt"
    assert not _compile(source)[0]["archives"]


def test_package_is_a_multiset_and_hints_use_only_physical_extensions():
    codec = "vn_unity_container:oxenfree-contextual-text"
    declared = {(codec, "package"), (codec, "dialogue")}
    source = {
        "name": "a.assets",
        "files": [{"name": "a.assets"}, {"name": "b.assets"}, {"name": "other.resS"}],
        "package": {"codec_id": codec, "config": {}},
        "rules": [{"kind": "dialogue", "pattern": "*.object", "codec": {"codec_id": codec}}],
    }

    def run():
        return builder.compile_catalog(declared, {"vn_unity_container": set()}, [source])

    result, audit = run()
    assert len(audit) == 2 and {kind for _, kind, _, _ in audit} == {"package", "dialogue"}
    [row] = result["packages"]
    assert row["file_extensions"] == [".assets", ".assets", ".ress"]
    assert row["single_file"] is False
    source["files"] = source["files"][:1]
    assert run()[0]["packages"][0]["single_file"] is True
    source["files"].append({"name": "library.dll"})
    blocked, _ = run()
    assert not blocked["packages"]
    assert set(blocked["hints"]) == {".assets"}
    assert {item["kind"] for item in blocked["hints"][".assets"]} == {"package", "dialogue"}


def test_catalog_is_reproducible_and_audits_every_declaration():
    result, audit = builder.build()
    wire = builder.CATALOG.read_bytes()
    assert wire.replace(b"\r\n", b"\n") == (builder.pack(result) + "\n").encode()
    assert 0 < len(wire) < 1 << 20
    counts = Counter((codec, kind) for codec, kind, _, _ in audit)
    assert counts and set(counts.values()) == {1}
    assert all(status in {"candidate", "hint-only", "excluded", "dedicated"} and reason
               for _, _, status, reason in audit)
    assert not re.search(rb'[/\\*?]|\d{6,}|[0-9a-f]{12,}', wire)
    assert all(item["kind"] in builder.CAPABILITIES and
               (item["codec_id"], item["kind"]) in counts and
               set(item) == {"codec_id", "kind"}
               for values in result["hints"].values() for item in values)
    assert set(result["hints"]) <= builder.HINT_EXTENSIONS
    assert not set(result["hints"]).intersection({".exe", ".dll", ".js", ".bat", ".ps1", ""})
    dedicated = {"vn_moon_locale:language-zip", "vn_yttd_mv:loose", "vn_artemis_pf6_plain:pfs"}
    assert dedicated.isdisjoint(row["codec_id"] for row in result["archives"])
    assert dedicated <= {codec for codec, _, status, _ in audit if status == "dedicated"}
    assert builder.PRESET_BINDINGS.isdisjoint(builder.TEXT | builder.TRANSPORTS)
    for kind in ("archive", "package"):
        for row in result[kind + "s"]:
            assert (row["codec_id"], kind) in counts
            assert row["members"] and row["extensions"]
            assert set(row["extensions"]) <= builder.EXTENSIONS
            for member in row["members"]:
                assert (member["codec_id"], member["kind"]) in counts
                assert member["kind"] in {"dialogue", "image"}
                assert set(member["extensions"]) <= builder.EXTENSIONS
                assert bool(member["extensions"]) != bool(member.get("extensionless"))
    packages = result["packages"]
    transports = result['archives'] + packages
    families = {row['codec_id'].partition(':')[0] for row in transports
                if any(m['kind'] == 'dialogue' for m in row['members'])}
    assert all(row['codec_id'].partition(':')[0] in families for row in transports)
    assert all(len(row['file_extensions']) <= 480 for row in packages)
    assert all(row['codec_id'] != 'vn_luca:pak-descriptor-view' for row in transports)
    assert any(p["single_file"] for p in packages)
    assert any(not p["single_file"] for p in packages)
    assert {m["config"]["locale"]: m["source_locale"]
            for p in packages if p["codec_id"] == "vn_nscript_nsp:script-set"
            for m in p["members"] if m["kind"] == "dialogue"} == {
        "jp": "ja", "cns": "zh-CN", "cnt": "zh-TW", "en": "en",
    }
