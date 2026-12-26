# SPDX-License-Identifier: GPL-3.0-only
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace

import pytest

from scriptneko.sdk import encode_rgba_png
from tools import xp3_morgana_duplicates as review


def _member(name='a.png', key='one', native=b'first'):
    return SimpleNamespace(name=name, key=key, size=1, state=SimpleNamespace(raw=native))


def _index(*members):
    return SimpleNamespace(members=members)


@pytest.mark.parametrize('title,size', [('morgana', 6), ('requiem', 20)])
def test_preview_is_limited_to_measured_sources(title, size):
    assert len(review._PAIRS[title]) == size
    assert all(len(bytes.fromhex(d)) == 32 for d in review._PAIRS[title])
    with pytest.raises(ValueError):
        review._find(title, _index(_member()))


def test_exact_name_set_and_no_unexpected_selection(monkeypatch):
    digest = sha256(b'a.png').hexdigest()
    monkeypatch.setitem(review._PAIRS, 'example', frozenset([digest]))
    one = _member()
    assert review._find('example', _index(one, _member('b.jpg', 'two'))) == {digest: one}
    for other in (_index(_member('A.png')), _index(one, _member(key='two'))):
        with pytest.raises(ValueError):
            review._find('example', other)


@pytest.mark.parametrize('project,edit,approval', [
    (True, True, False), (False, True, True), (True, False, True),
    (False, False, True), (True, True, 'yes'), (False, True, False),
])
def test_shared_rebuild_requires_all_explicit_inputs(tmp_path, project, edit, approval):
    with pytest.raises(ValueError):
        review.run('morgana', tmp_path, tmp_path, project=tmp_path if project else None,
                   edits=tmp_path if edit else None, confirm_shared=approval)
    assert not list(tmp_path.iterdir())


def test_no_nested_outputs_or_unknown_edits(tmp_path):
    p = tmp_path / 'project'
    p.mkdir()
    with pytest.raises(ValueError):
        review._separate(tmp_path, p)
    with pytest.raises(ValueError):
        review._separate(p, tmp_path)
    with pytest.raises(ValueError):
        review._inputs(p, {'a.png'})
    (p / 'a.png').write_bytes(b'abc')
    assert review._inputs(p, {'a.png'}) == {'a.png': b'abc'}
    (p / 'b.png').write_bytes(b'x')
    with pytest.raises(ValueError):
        review._inputs(p, {'a.png'})


def test_refuse_moved_entries_and_prior_duplicate_changes(monkeypatch):
    stock = _index(_member())
    for item in (_member(name='b.jpg'), _member(key='another')):
        with pytest.raises(ValueError):
            review._delta(stock, _index(item))
    edited = _index(_member(native=b'edited'))
    assert review._delta(stock, edited) == {'one'}
    monkeypatch.setattr(review.XP3ArchiveCodec, 'inspect', lambda *args: edited)
    with pytest.raises(ValueError):
        review._prior(BytesIO(), stock, {}, BytesIO(), {'one'})


def test_reject_project_bytes_not_reproduced_by_the_codec(monkeypatch):
    source = _index(_member())
    monkeypatch.setattr(review.XP3ArchiveCodec, 'inspect', lambda *args: source)
    monkeypatch.setattr(review, '_build', lambda a, b, c, d, out: out.write(b'expected'))
    assert review._prior(BytesIO(), source, {}, BytesIO(b'expected'), set()) == {}
    with pytest.raises(ValueError):
        review._prior(BytesIO(), source, {}, BytesIO(b'unexpected'), set())


def test_lossless_view_round_trip_and_dimensions():
    source = encode_rgba_png(2, 1, bytes([20, 40, 0, 255] * 2))
    other = encode_rgba_png(2, 1, bytes([24, 40, 0, 255] * 2))
    assert review._image('title.png', source, None) == (source, source)
    assert review._image('title.png', source, source) == (source, source)
    _, raw = review._image('title.png', source, other)
    assert review.decode_png_rgba(raw) == review.decode_png_rgba(other)
    with pytest.raises(ValueError):
        review._image('title.png', source, encode_rgba_png(1, 1, bytes(4)))
