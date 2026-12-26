"""Static Ren'Py detection across files. The inputs below are inert invented data."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from plugins.vn_renpy_container.scenario import RpySourceLiterals
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.vn_auto import renpy
from scriptneko.vn_auto.scan import Result, scan, validate_plan
from test_vn_auto_scan import providers


_BASE = b'label start:\n    actor "First"\n    "Second"\n'
_ACTOR = b'define actor = Character("A")\n'
_TL = (b'translate japanese scene_one:\n    # actor "First"\n    actor "First JA"\n'
       b'translate japanese strings:\n    old "Title"\n    new "Title JA"\n')


def _game(root, files):
    paths = {}
    for key, raw in {"renpy/__init__.py": b"# marker\n", **files}.items():
        file = root / key
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_bytes(raw)
        paths[key.casefold()] = key
    return paths


def _prepared(tmp_path, files, source, conflicts=()):
    paths = _game(tmp_path, files)
    result = Result()
    tracks = renpy.prepare(tmp_path, paths, source, result, lambda: None)
    renpy.finalize(tracks, set(conflicts), result)
    return tracks, result


def _document(tracks, path, source):
    codec = RpySourceLiterals()
    binding = renpy.binding(path, path[5:], source, frozenset(), tracks=tracks)
    assert binding
    doc = codec.parse(source, binding.config)
    assert codec.render(doc, {}, binding.config) == source
    edited = codec.render(doc, {doc.units[0].key: "Próba"}, binding.config)
    assert RpySourceLiterals().parse(edited, binding.config).units[0].source == "Próba"
    return [(u.speaker, u.source) for u in doc.units]


def test_cross_file_characters_and_dependencies(tmp_path):
    files = {"game/characters.rpy": b"# " + b"a" * 70000 + b"\n" + _ACTOR,
             "game/scene.rpy": _BASE, "game/saves/false.rpy": _ACTOR, "game/cache/false.rpy": _ACTOR,
             "game/decoy.rpy": (b'init python:\n    define actor = Character("Not live")\n'
                                 b'    data = """\ndefine actor = Character("Fake")\n"""\n')}
    tracks, result = _prepared(tmp_path, files, "ja")
    assert set(result.dependencies) == {"game/characters.rpy", "game/decoy.rpy", "game/scene.rpy"}
    assert tracks.actors == ("actor",)
    assert _document(tracks, "game/scene.rpy", _BASE) == [("actor", "First"), (None, "Second")]


@pytest.mark.parametrize("extra", [
    b'define actor = Character("B")\n', b'define actor = get_character()\n',
    b'default actor = None\n', b'define actor = Character("A")\n',
])
def test_conflicting_or_repeated_assignments_leave_only_narration(tmp_path, extra):
    files = {"game/cast.rpy": _ACTOR, "game/script.rpy": extra + _BASE}
    tracks, result = _prepared(tmp_path, files, "en")
    assert result.issues["character_conflict"] == 1
    assert _document(tracks, "game/script.rpy", extra + _BASE) == [(None, "Second")]


def test_packed_collision_cannot_identify_loose_speaker(tmp_path):
    files = {"game/Cast.rpy": _ACTOR, "game/script.rpy": _BASE}
    tracks, result = _prepared(tmp_path, files, "en", ["cast.rpy"])
    assert not tracks.actors
    assert result.issues["character_conflict"] == 1


@pytest.mark.parametrize("expr", [
    b"variable", b'"[variable]"', b'"A", dynamic=True', b'"A" + "B"', b'choose("A")',
])
def test_dynamic_name_declaration_does_not_authorize_a_speaker(tmp_path, expr):
    files = {"game/characters.rpy": b"define actor = Character(" + expr + b")\n", "game/story.rpy": _BASE}
    tracks, _ = _prepared(tmp_path, files, "ja")
    assert not tracks.actors
    assert _document(tracks, "game/story.rpy", _BASE) == [(None, "Second")]


def test_duplicate_declaration_in_same_source_is_reported(tmp_path):
    files = {"game/characters.rpy": _ACTOR + b'define actor = Character("Other")\n', "game/story.rpy": _BASE}
    tracks, result = _prepared(tmp_path, files, "en")
    assert not tracks.actors
    assert result.issues["character_conflict"] == 1


@pytest.mark.parametrize(("name", "expected"), [
    ("story_en.rpy", "en"), ("story_JP.rpy", "ja"), ("story_ja.rpyc", "ja"),
    ("story_zh-Hans.rpy", "zh-Hans"), ("story_zh_Hant.rpy", "zh-Hant"), ("story_PT-BR.rpy", "pt-BR"),
    ("story_vi.rpy", "vi"), ("story_tr.rpy", "tr"), ("tl/korean/scene.rpy", "ko"),
    ("tl/japanese/scene.rpy", "ja"), ("tl/unknown/scene.rpy", None)
])
def test_tracked_names_are_isolated_by_default(name, expected):
    assert renpy.language_variant("game/" + name)
    assert renpy.language_variant("game/archive.rpa", name)
    assert renpy._track(name.casefold())[1] == expected


def test_select_only_declared_tl_and_keep_old_unmodified(tmp_path):
    path = "game/tl/japanese/script.rpy"
    files = {"game/script.rpy": _ACTOR + _BASE, path: _TL, path + "c": b"cache",
             "game/tl/english/story.rpy": _TL.replace(b"japanese", b"english")}
    tracks, result = _prepared(tmp_path, files, "ja")
    assert result.languages == {"ja", "en"}
    assert tracks.admitted == {path}
    assert renpy.language_variant("game/script.rpy", tracks=tracks)
    assert renpy.language_variant(path + "c", tracks=tracks)
    assert renpy.language_variant("game/data.rpa", "scene.rpyc", tracks=tracks)
    assert _document(tracks, path, _TL) == [("actor", "First JA"), (None, "Title JA")]


@pytest.mark.parametrize("wrong", [
    _TL.replace(b"japanese", b"english"), _TL + _BASE, _TL + b"translate korean menu_title:\n    \"Other\"\n",
    b'init python:\n    a = """\ntranslate japanese scene_one:\n"""\n', b"# translate japanese scene:\n", _BASE,
])
def test_unqualified_tl_never_falls_back_to_unrelated_base(tmp_path, wrong):
    files = {"game/script.rpy": _BASE, "game/tl/japanese/story.rpy": wrong}
    tracks, result = _prepared(tmp_path, files, "ja")
    assert result.issues["track_unavailable"]
    assert all(renpy.language_variant(p, tracks=tracks) for p in files)


def test_paired_suffix_must_be_unique_and_cannot_mix_with_tl(tmp_path):
    files = {"game/path/scene_ja.rpy": _BASE, "game/path/scene_en.rpy": _BASE, "game/actor.rpy": _ACTOR,
             "game/random_ja.rpy": _BASE}
    tracks, result = _prepared(tmp_path, files, "ja")
    assert tracks.admitted == {"game/path/scene_ja.rpy"}
    assert result.languages == {"en", "ja"}
    assert _document(tracks, "game/path/scene_ja.rpy", _BASE) == [("actor", "First"), (None, "Second")]
    for item in ("game/path/scene_jp.rpy", "game/tl/japanese/story.rpy"):
        tracks, result = _prepared(tmp_path, {**files, item: _TL if "tl/" in item else _BASE}, "ja")
        assert not tracks.admitted
        assert result.issues["ambiguous"] and result.issues["track_unavailable"]


def test_archived_variants_are_hints_only(tmp_path):
    paths = _game(tmp_path, {"game/script.rpy": _BASE, "game/lang-de.rpa": b"unknown"})
    result = Result()
    tracks = renpy.prepare(tmp_path, paths, "ja", result, lambda: None)
    renpy.observe_members("game/data.rpa", [SimpleNamespace(name=p) for p in (
        "tl/japanese/script.rpyc", "tl/english/image.png", "intro_fr.rpyc")], tracks, result)
    renpy.finalize(tracks, set(), result)
    assert result.languages == {"ja", "de", "fr"}
    assert result.issues["track_unavailable"]
    assert renpy.language_variant("game/script.rpy", tracks=tracks)


def test_cancellation_and_scan_limits_do_not_accept_a_partial_cast(tmp_path, monkeypatch):
    paths = _game(tmp_path, {"game/script.rpy": _BASE, "game/characters.rpy": _ACTOR})

    def cancel():
        raise InterruptedError

    with pytest.raises(InterruptedError):
        renpy.prepare(tmp_path, paths, None, Result(), cancel)
    monkeypatch.setattr(renpy, "_BUDGET", len(_BASE))
    with pytest.raises(GameAssetError, match="budget"):
        renpy.prepare(tmp_path, paths, None, Result(), lambda: None)


def test_only_safe_loose_scripts_are_metadata():
    assert renpy.dependency_path("game/definitions/actors.RPY")
    for path in ("game/intro.rpyc", "game/cache/s.rpy", "game/saves/s.rpy", "game/../script.rpy",
                 "game//script.rpy", "game/CON.rpy", "game/foo.exe", "C:/game/s.rpy", Path("game/file.rpy")):
        assert not renpy.dependency_path(path)


@pytest.mark.parametrize("track", ["suffix", "tl", "base"])
def test_scanner_selects_one_source_track_and_seals_the_choice(tmp_path, track):
    selected = {"suffix": "game/scene_ja.rpy", "tl": "game/tl/japanese/story.rpy", "base": "game/story.rpy"}[track]
    files = {"game/characters.rpy": _ACTOR, "game/story.rpy": _BASE, selected: _TL if track == "tl" else _BASE}
    if track == "suffix":
        files["game/scene_en.rpy"] = _BASE
    _game(tmp_path, files)
    hit = scan(tmp_path, providers, source_locale="ja", target_locale="pl")
    assert hit.profile and hit.lines == 2 and hit.speaker_lines == 1
    assert {s.name for s in hit.profile.sources} == {selected}
    assert hit.profile.source_locales == (None if track == "base" else ("ja",))
    assert validate_plan(hit.profile) == renpy.PLUGIN_IDS
    assert "game/characters.rpy" in hit.dependencies
    assert all(record["edited_sha256"] != record["noop_sha256"] for record in hit.evidence)
    assert all((tmp_path / path).read_bytes() == raw for path, raw in files.items())


@pytest.mark.parametrize(("extension", "raw"), [
    ("rpy", b'translate english topic:\n    # actor "Original"\n    actor ""\n'),
    ("rpy", b'translate english strings:\n    old "Title"\n    new ""\n'),
    ("rpyc", b"unqualified compiled language table"),
])
def test_unavailable_english_template_requires_explicit_base(tmp_path, extension, raw):
    files = {"game/characters.rpy": _ACTOR, "game/story.rpy": _BASE,
             "game/tl/english/story." + extension: raw}
    _game(tmp_path, files)
    en = scan(tmp_path, providers, source_locale="en", target_locale="pl")
    assert en.languages == {"en"}
    assert not en.profile and en.issues["track_unavailable"]
    base = scan(tmp_path, providers, source_locale="en", target_locale="pl", renpy_base=True)
    assert base.profile and base.lines == 2 and base.speaker_lines == 1
    assert base.profile.source_locales is None
    assert {s.name for s in base.profile.sources} == {"game/story.rpy"}
    assert validate_plan(base.profile) == renpy.PLUGIN_IDS
