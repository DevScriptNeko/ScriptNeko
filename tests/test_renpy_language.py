"""Inert fixtures. These tests never import, compile or run a game's sources."""
from io import BytesIO
import json
from zipfile import ZipFile

import pytest

from plugins.vn_renpy_container.scenario import RpySourceLiterals
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.vn_auto.renpy_language import build_language_pack


_BASE = (b'define a = Character("A")\nlabel start:\n    a "Hello [name]"\n'
         b'    menu:\n        "Right":\n            "Bye"\n')
_MENU = b'screen preferences():\n    tag menu\n    pass\n'
_PATH = 'game/script.rpy'
_CONFIG = {'variant': 'rpy-8.0.3-source-literals-v1', 'characters': ['a']}


def _game(root, script=_BASE, menu=_MENU, *, modern=False):
    files = {
        'renpy/__init__.py': b'raise Exception("inert")\nversion_tuple = (' + (
            b'8, 0, 3' if modern else b'7, 4, 1') + b', vc_version)\n',
        'renpy/vc_version.py': b'vc_version = ' + (b'22090809\n' if modern else b'1270\n'),
        _PATH: script, 'game/screens.rpy': menu,
    }
    for path, data in files.items():
        file = root / path
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_bytes(data)
    return files


def _edit(text, changes):
    codec = RpySourceLiterals()
    doc = codec.parse(text, _CONFIG)
    return codec.render(doc, {doc.units[n].key: value for n, value in changes.items()}, _CONFIG)


def _export(root, data, locale='pl', **kwargs):
    return build_language_pack(root, {_PATH: data}, locale, codec=RpySourceLiterals(), **kwargs)


@pytest.mark.parametrize('modern', [False, True])
def test_original_untouched_additive_native_strings_and_preferences(tmp_path, modern):
    files = _game(tmp_path, modern=modern)
    new = 'Cześć  [name]!\n"Quoted" \\ śnieg'
    edited = _edit(_BASE, {0: new, 1: 'W prawo'})
    result = _export(tmp_path, edited, 'pt-BR', caption='Português')
    assert result.engine == ('8.0.3.22090809' if modern else '7.4.1.1270')
    assert result.strings == result.lines == 2
    assert result.language == 'scriptneko_pt_br'
    assert _export(tmp_path, edited, 'pt-BR', caption='Português').data == result.data
    with ZipFile(BytesIO(result.data)) as archive:
        table, screen = archive.namelist()
        assert table == 'game/tl/scriptneko_pt_br/scriptneko_strings.rpy'
        assert screen == 'game/scriptneko_language.rpy'
        script = archive.read(table)
        header, *pairs = script.decode().splitlines()
        assert header == 'translate scriptneko_pt_br strings:'
        assert [json.loads(row[8:]) for row in pairs] == ['Hello [name]', new, 'Right', 'W prawo']
        codec = RpySourceLiterals()
        parsed = codec.parse(script, _CONFIG)
        assert [unit.source for unit in parsed.units] == [new, 'W prawo']
        assert codec.render(parsed, {}, _CONFIG) == script
        menu = archive.read(screen).decode()
        assert 'renpy.get_screen("preferences")' in menu
        assert '_transient=True' in menu
        assert 'config.interact_callbacks.append(' in menu
        assert 'textbutton "Português" action Language("scriptneko_pt_br")' in menu
        assert 'action Language(None)' in menu
        assert 'config.language =' not in menu
    assert {f.relative_to(tmp_path).as_posix(): f.read_bytes() for f in tmp_path.rglob('*') if f.is_file()} == files


def test_never_copy_game_statements_or_interpolate_data_as_code(tmp_path):
    raw = b'label start:\n    $ forbidden()\n    "Item"\n'
    _game(tmp_path, raw)
    text = 'Translated"\n    $ other()\n    "'
    result = _export(tmp_path, _edit(raw, {0: text}), caption='x"\n    $ other()')
    with ZipFile(BytesIO(result.data)) as archive:
        table, screen = archive.namelist()
        data = archive.read(table).decode()
        assert 'forbidden' not in data and len(data.splitlines()) == 3
        assert json.loads(data.splitlines()[2][8:]) == text
        assert b'other' not in archive.read(screen)
        assert b'textbutton "pl"' in archive.read(screen)


@pytest.mark.parametrize('locale', ['foo/bar', 'pl"\ninit python:', '..', 'xxxxxxxx', 'ru_ru', None])
def test_reject_language_injection(tmp_path, locale):
    _game(tmp_path)
    with pytest.raises(GameAssetError):
        _export(tmp_path, _edit(_BASE, {1: 'Prawo'}), locale)


@pytest.mark.parametrize('edits', [{0: 'A'}, {0: 'A', 1: 'B'}, {1: 'A'}])
def test_global_repeated_sources_must_have_one_unambiguous_target(tmp_path, edits):
    text = b'label start:\n    "Hello"\n    "Hello"\n'
    _game(tmp_path, text)
    with pytest.raises(GameAssetError) as error:
        _export(tmp_path, _edit(text, edits))
    assert error.value.code == 'renpy_repeated'
    result = _export(tmp_path, _edit(text, {0: 'A', 1: 'A'}))
    assert (result.lines, result.strings) == (2, 1)


@pytest.mark.parametrize('key', ['Right', 'Right{#extra}'])
def test_also_check_unchanged_files_and_renpy_context_fallback(tmp_path, key):
    _game(tmp_path)
    (tmp_path / 'game/other.rpy').write_text(f'label other:\n    "{key}"\n')
    with pytest.raises(GameAssetError) as error:
        _export(tmp_path, _edit(_BASE, {1: 'Prawo'}))
    assert error.value.code == 'renpy_repeated'


@pytest.mark.parametrize('name,payload', [
    ('game/scriptneko_language.rpyc', b'cache'),
    ('game/tl/ScriptNeko_pl/old.rpy', b'none'),
    ('game/existing.rpy', b'translate scriptneko_pl strings:\n    old "A"\n    new "B"\n'),
    ('game/extra.rpy', _MENU),
    ('game/archive.rpa', b'opaque'),
    ('game/extra.rpyc', b'opaque'),
    ('game/transforms.rpyc', b'opaque'),
    ('game/unpaired.rpymc', b'opaque'),
    ('lock.txt', b'opaque'),
    ('game/extra.rpy', b'define config.force_archives = True\n'),
    ('renpy/vc_version.py', b'vc_version = 99999\n'),
    ('game/screens.rpy', b'init python:\n    text = """\nscreen preferences():\n    pass\n"""\n'),
    ('game/screens.rpy', b'screen preferences(tab):\n    pass\n'),
])
def test_fail_closed_on_existing_selector_opaque_inputs_and_unsupported_ui(tmp_path, name, payload):
    _game(tmp_path)
    path = tmp_path / name
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(payload)
    with pytest.raises(GameAssetError) as error:
        _export(tmp_path, _edit(_BASE, {1: 'Prawo'}))
    assert error.value.code in ('renpy_unsupported', 'renpy_conflict')
    assert path.read_bytes() == payload


@pytest.mark.parametrize('edited', [
    _BASE, _BASE.replace(b'Right', b'Direct') + b'\n$ forbidden()\n',
    _BASE.replace(b'[name]', b'[other]'), _BASE.replace(b'a "Hello', b'"Hello'),
    _BASE.replace(b'Right', b''), _BASE.replace(b'Right', b'Right{a=click}'),
])
def test_no_silent_fallback_for_removed_lines_control_changes_or_executable_changes(tmp_path, edited):
    _game(tmp_path)
    with pytest.raises(GameAssetError):
        _export(tmp_path, edited)


def test_reject_mixed_track_or_unknown_script(tmp_path):
    _game(tmp_path)
    for name in ('game/tl/en/script.rpy', 'game/different.rpy', '../game/script.rpy', 'game/file.rpyc'):
        with pytest.raises(GameAssetError):
            build_language_pack(tmp_path, {name: _edit(_BASE, {1: 'Prawo'})}, 'pl', codec=RpySourceLiterals())
