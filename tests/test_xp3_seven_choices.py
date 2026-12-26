# SPDX-License-Identifier: GPL-3.0-only
from hashlib import sha256
from io import BytesIO

import pytest

from plugins.vn_kirikiri.seven_days import CONDITION
from scriptneko.sdk import FormatError
from tools import xp3_seven_choices as choices


@pytest.fixture
def synthetic(monkeypatch):
    story = 'scenario/synthetic-choice.ks'
    lines = [CONDITION, '[setsel text="A" target="*one"]', '[else]',
             '[setsel text="…" target="*one"]', '[endif]', CONDITION,
             '[if exp="flag"][setsel text="B" target="*two"][endif]', '[else]',
             '[if exp="flag"][setsel text="道" target="*two"][endif]', '[endif]', CONDITION,
             '@setsel text="C" target="*scene"', '[else]',
             '[setsel text="次" target="*scene[old]"]', '[endif]']
    lines = [line + '\r\n' for line in lines]
    text = ''.join(lines)
    data = choices.ui.encoding(lines)
    pin = sha256(''.join(lines[10:]).encode('utf-16-le')).hexdigest()
    monkeypatch.setitem(choices._SPECIAL, (story, 14), pin)
    layout = choices.native._layout(lines, {0, 5, 10})
    monkeypatch.setitem(choices.native._LAYOUTS, layout,
                        (choices.native.boundary.signature(story), 'display', '',
                         choices.native.boundary.signature([text])))
    return data, 'member-000123', story


def test_visual_choices_only(synthetic):
    data, member, story = synthetic
    _, fields = choices.parse_story(data, member, story)
    assert [f.source for f in fields.values()] == ['…', '道', '次']
    unchanged = {key: f.source for key, f in fields.items()}
    assert choices.render_story(data, member, story, unchanged) == data
    values = dict(zip(fields, ['Wróć', 'Droga', 'Dalej'], strict=True))
    changed = choices.render_story(data, member, story, values)
    line = changed[2:].decode('utf-16-le').splitlines()
    assert line[3] == '[setsel text="…" target="*one" snchoicedisplay="Wróć"]'
    assert line[8] == '[if exp="flag"][setsel text="道" target="*two" snchoicedisplay="Droga"][endif]'
    assert line[13] == '[setsel text="次" target="*scene[old]" snchoicedisplay="Dalej"]'
    assert choices.render_story(changed, member, story, unchanged) == data


@pytest.mark.parametrize('bad', [
    '', ' x', 'unclosed"', '&expr', 'a;b', '@command', '\\a', 'x\x60', '[jump]', '%s', 'line\nnext',
    'x' * 129, '<b>', 'a$' + '{value}', '\x00', '\ufeff', 'a\u202eb', None, 2,
])
def test_bad_value(synthetic, bad):
    with pytest.raises(FormatError):
        choices.render_story(*synthetic, {'member-000123-ja-4': bad})


@pytest.mark.parametrize('old,new', [
    ('*scene[old]', 'different'), ('*two', '*other'), ('[else]', '[endif]'), ('A', 'Q'),
    ('[if exp="flag"]', '[if exp="other"]'), ('text="道"', 'text="道" snchoicedisplay="道"'),
    ('*one"', '*one" snchoicedisplay="x" snchoicedisplay="y"'),
])
def test_altered_key_or_routing_fails(synthetic, old, new):
    data, member, story = synthetic
    with pytest.raises(FormatError):
        choices.parse_story(data.replace(old.encode('utf-16-le'), new.encode('utf-16-le')), member, story)


def test_wrong_scenario_or_edit_identity(synthetic):
    data, member, story = synthetic
    with pytest.raises(FormatError):
        choices.parse_story(data, member, story + '.copy')
    with pytest.raises(FormatError):
        choices.render_story(*synthetic, {'missing': 'X'})
    with pytest.raises(FormatError):
        choices._unique([('x', 'one'), ('x', 'two')])


def test_renderer_requires_exact_layout_and_preserves_history(monkeypatch):
    key = choices._CUSTOM
    lines = ['; spacer\r\n'] * 174
    lines[155] = 'drawTextButton(button, elm.text);\r\n'
    lines[173] = 'var histText = "「Próba %s!!?".sprintf(text);\r\n'
    raw = choices.ui.encoding(lines)
    lines[173] = lines[173].replace('Próba', '\0')
    monkeypatch.setitem(choices.ui._SHAPE, 'ja-choice', sha256(choices.ui.encoding(lines)).hexdigest())
    active = choices.renderer(key, raw, False)
    assert choices.renderer(key, active, True) == raw
    assert active[2:].decode('utf-16-le').splitlines()[173] == raw[2:].decode('utf-16-le').splitlines()[173]
    with pytest.raises(FormatError):
        choices.renderer(key, active, False)
    with pytest.raises(FormatError):
        choices.renderer(key, raw, True)
    with pytest.raises(FormatError):
        choices.renderer(key, active.replace('button'.encode('utf-16-le'), b'B\x00'), True)


def test_disallow_partial_and_unapproved_changes(monkeypatch):
    monkeypatch.setattr(choices, '_source', lambda *args: (None, BytesIO(), None))
    monkeypatch.setattr(choices, '_collect', lambda *args: ({'one': 'A'}, {'one': BytesIO(b'edit')}))
    output = BytesIO()
    for flag in (False, None, 1, 'true'):
        with pytest.raises(FormatError):
            choices.build(BytesIO(), output, {'one': 'B'}, allow_renderers=flag)
        assert not output.getvalue()


def test_exclusive_publish(tmp_path):
    install = tmp_path / 'game'
    install.mkdir()
    with pytest.raises(FormatError):
        with choices._publish(install / 'file.xp3', install):
            pytest.fail('must refuse to write inside the installation')
    out = tmp_path / 'new.xp3'
    with pytest.raises(RuntimeError):
        with choices._publish(out, install) as fp:
            fp.write(b'partial')
            raise RuntimeError
    assert not out.exists()
    with choices._publish(out, install) as fp:
        fp.write(b'complete')
    with pytest.raises(FormatError):
        with choices._publish(out, install):
            pytest.fail('must refuse to overwrite')
    assert out.read_bytes() == b'complete'


def test_cli_build_cannot_replace_input(tmp_path, monkeypatch):
    folder = tmp_path / 'game'
    folder.mkdir()
    original = folder / 'data.xp3'
    original.write_bytes(b'original')
    translations = tmp_path / 'edits.json'
    translations.write_text('{"a":"Translated"}', encoding='utf-8')
    output = tmp_path / 'new.xp3'
    project = tmp_path / 'project.xp3'
    project.write_bytes(b'project')

    def fake(source, dest, edits, *, allow_renderers, project):
        assert source.read() == b'original' and project.read() == b'project'
        assert edits == {'a': 'Translated'} and allow_renderers is True
        dest.write(b'result')
        return {}

    args = ['choices', 'build', str(folder), str(translations), '--project', str(project),
            '--allow-renderers', '--output', str(output)]
    monkeypatch.setattr(choices.sys, 'argv', args)
    monkeypatch.setattr(choices, 'build', fake)
    choices.cli()
    assert output.read_bytes() == b'result'
    with pytest.raises(FormatError):
        choices.cli()
    assert original.read_bytes() == b'original' and project.read_bytes() == b'project'
