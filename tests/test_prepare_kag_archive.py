# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

import pytest

from scriptneko.vn_auto import kiri_kag
from tests.test_rewrite_xp3 import fixture
from tools import prepare_kag_archive as prep


def test_preparation_matches_scanner():
    assert sorted((p.path, p.size, p.digest) for p in prep._PARTS) == sorted(
        (a.path, a.size, a.digest) for a in kiri_kag._ARCHIVES)


def test_archive_only_and_no_overwrite(tmp_path, monkeypatch):
    data = fixture()
    buf = BytesIO()
    with ZipFile(buf, 'w') as archive:
        archive.writestr('folder/data.xp3', data)
        archive.writestr('unused.exe', b'never executed')
    source = tmp_path / 'sample.zip'
    source.write_bytes(buf.getvalue())
    part = prep.Part(sha256(source.read_bytes()).hexdigest(), 'zip', 'folder/data.xp3',
                     0, 'data.xp3', len(data), sha256(data).hexdigest())
    monkeypatch.setattr(prep, '_PARTS', (part,))
    dst = tmp_path / 'output'
    output = prep.prepare(source, dst)
    assert list(dst.iterdir()) == [output]
    assert output.name == 'data.xp3' and output.read_bytes() == data
    with pytest.raises(FileExistsError):
        prep.prepare(source, dst)
    assert source.read_bytes() == buf.getvalue() and output.read_bytes() == data


def test_explicit_choice_validated_before_launch_or_writes(tmp_path, monkeypatch):
    source = tmp_path / 'unknown.exe'
    source.write_bytes(b'Not a supported file')
    monkeypatch.setattr(prep, '_nsis', lambda *args: pytest.fail('must not launch'))
    dst = tmp_path / 'dst'
    with pytest.raises(ValueError):
        prep.prepare(source, dst)
    part = replace(prep._PARTS[0], package=sha256(source.read_bytes()).hexdigest(), kind='nsis')
    monkeypatch.setattr(prep, '_PARTS', (part, replace(part, path='patch.xp3')))
    with pytest.raises(ValueError, match='separate folders'):
        prep.prepare(source, dst)
    assert not dst.exists()


def test_modified_stream_is_not_materialized(tmp_path, monkeypatch):
    source = tmp_path / 'sample'
    source.write_bytes(b'Dummy' + fixture())
    part = prep.Part(sha256(source.read_bytes()).hexdigest(), 'embedded', '', 5,
                     'data.xp3', len(fixture()), '0' * 64)
    monkeypatch.setattr(prep, '_PARTS', (part,))
    with pytest.raises(ValueError):
        prep.prepare(source, tmp_path / 'dst', 'data')
    assert not (tmp_path / 'dst').exists()
