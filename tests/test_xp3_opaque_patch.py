"""A readable base alone cannot establish what an unindexed patch replaces."""

import pytest

from scriptneko.vn_auto.scan import scan
from test_rewrite_xp3 import fixture
from test_vn_auto_scan import providers
from test_vn_auto_xp3_index import terminated
from test_vn_auto_xp3_plain import FILES, SCRIPT


def _scan_pair(root, name, patch):
    base = fixture(FILES)
    (root / 'data.xp3').write_bytes(base)
    (root / name).write_bytes(patch)
    report = scan(root, providers, target_locale='en')
    assert (root / 'data.xp3').read_bytes() == base
    assert (root / name).read_bytes() == patch
    return report


@pytest.mark.parametrize('name', ['patch.xp3', 'Patch2.xp3', 'patch-en.xp3', 'patch_ja.xp3'])
@pytest.mark.parametrize('patch', [
    pytest.param(terminated(tails=(bytes(2), b'')), id='mixed-name-tails'),
    pytest.param(terminated(tails=(b'FICT', b''), zipped=True), id='unsupported-info'),
    pytest.param(fixture(FILES)[:-1], id='truncated-index'),
    pytest.param(bytes(64), id='zero-header'),
])
def test_unreadable_patch_index_blocks_base_only_plan(tmp_path, name, patch):
    report = _scan_pair(tmp_path, name, patch)
    assert report.profile is None
    assert report.issues['ambiguous'] > 0
    assert 'patch_unknown' in report.public()['xp3_notes']
    assert not report.witnesses and not report.evidence
    assert (report.lines, report.images) == (0, 0)


def test_readable_patch_index_with_different_names_preserves_valid_base(tmp_path):
    # A bad payload checksum does not obscure the member names in the index.
    patch = fixture([('other.ks', [(1, SCRIPT)])], bad_checksum=True)
    report = _scan_pair(tmp_path, 'patch.xp3', patch)
    assert [source.name for source in report.profile.sources] == ['data.xp3']
    assert (report.lines, report.images) == (1, 1)
    assert report.issues['roundtrip'] and not report.issues['ambiguous']
    assert 'integrity' in report.xp3_notes and 'patch_unknown' not in report.xp3_notes


def test_readable_name_collision_is_not_an_unknown_patch(tmp_path):
    # Extra opaque chunks forbid editing this archive, but the names are public.
    report = _scan_pair(tmp_path, 'patch.xp3', fixture(FILES, unknown=True))
    assert report.profile is None and report.issues['ambiguous']
    assert 'patch_unknown' not in report.xp3_notes


def test_uniform_name_terminators_allow_disjoint_patch(tmp_path):
    distinct = [('other.ks', FILES[0][1]), ('other.png', FILES[1][1])]
    report = _scan_pair(tmp_path, 'patch.xp3', terminated(files=distinct, zipped=True))
    assert {source.name for source in report.profile.sources} == {'data.xp3', 'patch.xp3'}
    assert (report.lines, report.images) == (2, 2)
    assert 'patch_unknown' not in report.xp3_notes
