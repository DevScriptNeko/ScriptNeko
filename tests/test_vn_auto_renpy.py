"""Synthetic, inert data only. No engine runtime, game code or pickle loader."""

from io import BytesIO

import pytest

from plugins.vn_renpy_container.archive import RPA3ArchiveCodec, RPA3Python2ArchiveCodec
from plugins.vn_renpy_container.compiled_editable import EditableCompiledRpycLiterals
from plugins.vn_renpy_container.raster import RenpyRasterCodec
from plugins.vn_renpy_container.scenario import RpySourceLiterals
from scriptneko.sdk import FormatError, GameAssetError, SingleFileArchiveCodec, encode_rgba_png
from scriptneko.vn_auto import renpy
from test_rewrite_renpy_container import fixture as rpa
from test_rewrite_rpyc import fixture as rpc2, say, text


_PATH = "game/assets.rpa"
_V7 = {"renpy/__init__.py": b"version_tuple = (7, 3, 5, vc_version)\r\n",
       "renpy/vc_version.py": b"vc_version = 606\r\n"}
_V8 = {"renpy/__init__.py": b'version_tuple = VersionTuple(*(int(i) for i in version.split(".")))\n',
       "renpy/vc_version.py": b"version = '8.3.0.24082114'\n"}


def _candidates(data, metadata):
    return renpy.candidates(_PATH, data, frozenset({_PATH, *metadata}), metadata)


@pytest.mark.parametrize("version,codec,protocol", [(_V7, RPA3Python2ArchiveCodec, 2), (_V8, RPA3ArchiveCodec, 4)])
def test_native_mixed_rebuild_selects_compiled_script_and_matching_archive_protocol(version, codec, protocol):
    compiled = rpc2([say(text("A line"), who="actor")], variant="rpc2")
    png = encode_rgba_png(1, 1, b"\xff\x01\x02\xff")
    raw = rpa([("a.rpy", b'ignore "archive source"'), ("a.rpyc", compiled), ("art.png", png)], protocol=protocol)
    container, = _candidates(raw, version)
    reader = codec()
    assert container.codec_id == reader.codec_id
    src, cfg = BytesIO(raw), container.config
    index = reader.inspect(src, cfg)
    identical = BytesIO()
    reader.rebuild(src, index, {}, identical, cfg)
    assert identical.getvalue() == raw
    shadow, script, art = index.members
    names = frozenset(m.name for m in index.members)
    assert not renpy.member_candidate(_PATH, shadow.name)
    assert renpy.binding(_PATH, shadow.name, b'ignore "archive source"', names, version) is None
    text_rule = renpy.binding(_PATH, script.name, compiled, names, version)
    image_rule = renpy.binding(_PATH, art.name, png, names, version)
    editor, image = EditableCompiledRpycLiterals(), RenpyRasterCodec()
    assert text_rule.codec_id == editor.format_id and image_rule.codec_id == image.codec_id
    document = editor.parse(compiled, text_rule.config)
    line, = document.units
    assert (line.speaker, line.source) == ("actor", "A line")
    assert editor.render(document, {}, text_rule.config) == compiled
    changed = editor.render(document, {line.key: "Zażółć"}, text_rule.config)
    original = image.decode(png, image_rule.config)
    assert image.encode(original, {}, image_rule.config) == png
    pixel = encode_rgba_png(1, 1, b"\x01\x10\x03\xff")
    changed_png = image.encode(original, {original.frames[0].frame_id: pixel}, image_rule.config)
    target = BytesIO()
    reader.rebuild(src, index, {script.key: BytesIO(changed), art.key: BytesIO(changed_png)}, target, cfg)
    fresh = codec()
    reopened = fresh.inspect(target, cfg)
    assert reopened.state.protocol == protocol
    members = {}
    for member in reopened.members:
        output = BytesIO()
        fresh.read_member(target, reopened, member.key, output, cfg)
        members[member.name] = output.getvalue()
    assert members[shadow.name] == b'ignore "archive source"'
    assert EditableCompiledRpycLiterals().parse(members[script.name], text_rule.config).units[0].source == "Zażółć"
    assert RenpyRasterCodec().decode(members[art.name], image_rule.config).frames[0].png == pixel


@pytest.mark.parametrize("metadata", [
    {}, {"renpy/__init__.py": _V7["renpy/__init__.py"]},
    {**_V7, "renpy/vc_version.py": b"vc_version = 607"},
    {**_V7, "renpy/vc_version.py": b"vc_version = 606\nvc_version = 605"},
    {**_V7, "renpy/__init__.py": b"if PY2:\n    version_tuple = (7, 3, 5, vc_version)\n"},
    {**_V7, "renpy/__init__.py": b'"""\nversion_tuple = (7, 3, 5, vc_version)\n"""'},
    {**_V7, "renpy/__init__.py": b"\xff"},
    {**_V7, "renpy/vc_version.py": b"vc_version = do_not_execute()"},
    {**_V8, "renpy/vc_version.py": _V7["renpy/vc_version.py"]},
])
def test_rpc2_signature_and_archive_never_guess_a_runtime(metadata):
    assert not _candidates(rpa(), metadata)
    assert renpy.binding(_PATH, "a.rpyc", b"RENPY RPC2", frozenset(), metadata) is None


_DUAL = {
    "renpy/__init__.py": (b'if PY2:\n    version_tuple = (7, 5, 3, vc_version)\n'
                          b'else:\n    version_tuple = (8, 0, 3, vc_version)\n'),
    "renpy/vc_version.py": b"vc_version = 22090809\n",
}
_PY2 = {f"lib/python2.7/{module}.pyo" for module in ("os", "site", "types")}
_PY3 = {f"lib/python3.9/{module}.pyc" for module in ("os", "site", "types")}


@pytest.mark.parametrize("library,expected,codec", [
    (_PY2, "7.5.3.22090809", RPA3Python2ArchiveCodec),
    (_PY3, "8.0.3.22090809", RPA3ArchiveCodec),
])
def test_dual_version_uses_only_unambiguous_bundled_runtime_names(library, expected, codec):
    paths = frozenset({*_DUAL, *library, _PATH})
    runtime = renpy.runtime(paths, _DUAL)
    assert runtime == expected
    hints = renpy.candidates(_PATH, rpa(), paths, _DUAL, runtime)
    assert hints[0].codec_id == codec.codec_id
    compiled = rpc2([say(text("A line"))], variant="rpc2")
    rule = renpy.binding(_PATH, "a.rpyc", compiled, frozenset(), _DUAL, runtime)
    assert EditableCompiledRpycLiterals().parse(compiled, rule.config).units[0].source == "A line"


@pytest.mark.parametrize("library", [set(), _PY2 | _PY3, _PY2 - {"lib/python2.7/os.pyo"},
                                     _PY2 | {"lib/py3-windows-x86_64/file"}])
def test_dual_version_rejects_conflicting_or_missing_runtime(library):
    paths = frozenset({*_DUAL, *library, _PATH})
    assert renpy.runtime(paths, _DUAL) is None
    assert not renpy.candidates(_PATH, rpa(), paths, _DUAL)
    assert renpy.binding(_PATH, "a.rpyc", b"RENPY RPC2", frozenset(), _DUAL, None) is None


def test_reject_single_declaration_when_standard_library_conflicts():
    assert renpy.runtime(_PY3, _V7) is None
    assert renpy.runtime(_PY2, _V8) is None
    assert not renpy.candidates(_PATH, rpa(), frozenset({*_V7, *_PY3}), _V7, None)


def test_all_declared_runtime_variants_are_native_editable_formats():
    editor = EditableCompiledRpycLiterals()
    for version in renpy._DIALECTS:
        raw = rpc2([say(text("A line"))], variant="rpc2")
        rule = renpy.binding(_PATH, "a.rpyc", raw, frozenset(), runtime=version)
        assert rule.codec_id == editor.format_id
        document = editor.parse(raw, rule.config)
        assert document.units[0].source == "A line"
        assert editor.render(document, {}, rule.config) == raw


@pytest.mark.parametrize("release,build", [("6, 13, 11", "1715"), ("6, 16, 5", "525")])
def test_legacy_dialogue_requires_matching_runtime_and_valid_zlib(release, build):
    metadata = {"renpy/__init__.py": f"version_tuple = ({release}, vc_version)\n".encode(),
                "renpy/vc_version.py": f"vc_version = {build}\n".encode()}
    raw = rpc2([say(text("A line"), who="m")])
    rpc = rpc2([say(text("A line"))], variant="rpc2")
    path = "game/story.rpyc"
    paths = frozenset({path, *metadata})
    assert renpy.candidates(path, raw, paths, metadata)
    assert not renpy.candidates(path, raw, paths, _V7)
    assert not renpy.candidates(path, rpc, paths, metadata)
    assert not renpy.candidates(path, raw, paths | {"game/story.rpy"}, metadata)
    assert _candidates(rpa(protocol=2), metadata)[0].codec_id.endswith("rpa3-py2")
    for container in (_PATH, path):
        rule = renpy.binding(container, "story.rpyc", raw, frozenset(), metadata)
        assert not renpy.binding(container, "story.rpyc", rpc, frozenset(), metadata)
        editor = EditableCompiledRpycLiterals()
        doc = editor.parse(raw, rule.config)
        assert editor.render(doc, {}, rule.config) == raw
        edited = editor.render(doc, {doc.units[0].key: "Próba"}, rule.config)
        assert edited[-16:] == raw[-16:]
        assert editor.parse(edited, rule.config).units[0].source == "Próba"
        with pytest.raises(FormatError):
            editor.parse(raw[:-1], rule.config)


def test_language_variants_cannot_be_merged_into_default_dialogue():
    raw = rpc2([say(text("One line"))], variant="rpc2")
    for member in ("tl/japanese/story.rpyc", "story_JP.rpyc", "story_kr.rpyc", "story_PT-BR.rpyc"):
        assert not renpy.binding(_PATH, member, raw, frozenset(), _V7)
        assert not renpy.candidates("game/" + member, raw, frozenset(_V7), _V7)
    assert not renpy.candidates("game/lang-de.rpa", rpa(protocol=2), frozenset(_V7), _V7)
    assert renpy.binding(_PATH, "story.rpyc", raw, frozenset(), _V7)


def test_locked_and_mismatched_data_rejected_by_codec_without_fallback():
    raw = rpa(protocol=4)
    hint, = _candidates(raw, _V7)
    with pytest.raises(GameAssetError):
        RPA3Python2ArchiveCodec().inspect(BytesIO(raw), hint.config)
    locked = rpc2([say(text("Owned"))], variant="rpc2", key="locked")
    rule = renpy.binding(_PATH, "a.rpyc", locked, frozenset(), _V7)
    with pytest.raises(FormatError) as caught:
        EditableCompiledRpycLiterals().parse(locked, rule.config)
    assert caught.value.diagnostic.code == "locked"
    assert not _candidates(b"RPA-3.0 0000000000000000 12345678\n", _V7)
    assert not _candidates(b"RPA-3.0 damaged\n", _V7)


def test_loose_source_uses_explicit_declarations_and_excludes_compiled_sibling():
    metadata = {**_V7, "game/script.rpy": (
        b'define actor = Character("A")\n'
        b'# define fake = Character("F")\n'
        b'init python:\n    define hidden = Character("H")\n'
        b'    data = """\ndefine decoy = Character("D")\n"""\n'
        b'define other = object()\ndefine return = Character("R")\n')}
    path = "game/scene/part.rpy"
    source = (b'define local = Character("L")\nlabel start:\n'
              b'    actor "First"\n    local "Second"\n    fake "Omit"\n'
              b'    hidden "Omit"\n    decoy "Omit"\n    other "Omit"\n    "Third"\n')
    paths = frozenset({*metadata, path, path + "c"})
    assert not renpy.candidates(path + "c", b"RENPY RPC2", paths, metadata)
    hint, = renpy.candidates(path, source, paths, metadata)
    codec = SingleFileArchiveCodec("vn_renpy_container:loose")
    assert hint.codec_id == codec.codec_id
    member, = codec.inspect(BytesIO(source), hint.config).members
    assert member.name == "scene/part.rpy"
    rule = renpy.binding(path, member.name, source, frozenset({member.name}), metadata)
    assert rule.config["characters"] == ["actor", "local"]
    editor = RpySourceLiterals()
    parsed = editor.parse(source, rule.config)
    assert [(u.speaker, u.source) for u in parsed.units] == [("actor", "First"), ("local", "Second"), (None, "Third")]
    assert editor.render(parsed, {}, rule.config) == source
    changed = editor.render(parsed, {parsed.units[0].key: "Pierwsza"}, rule.config)
    assert changed == source.replace(b"First", b"Pierwsza")
    assert RpySourceLiterals().parse(changed, rule.config).units[0].source == "Pierwsza"


def test_omit_unrelated_assets_and_inconsistent_headers():
    for path in ("game/saves/x.png", "game/cache/script.rpy", "renpy/common/x.rpy", "game/run.py", "other.rpa"):
        assert not renpy.interested(path)
    assert not renpy.candidates("game/a.png", b"", frozenset())
    assert renpy.binding(_PATH, "a.png", b"RIFF1234WEBP", frozenset(), _V7) is None
    assert renpy.binding(_PATH, "a.rpyc", b"unsupported", frozenset(), _V7) is None
    assert renpy.binding(_PATH, "a.jpg", b"\xff\xd8\xff", frozenset(), _V7) is None
    assert renpy.binding(_PATH, "a.webp", b"RIFF1234WEBP", frozenset(), _V7).config == {"format": "webp"}
