# SPDX-License-Identifier: GPL-3.0-only
"""End-to-end, synthetic XP3/PIMG exercises with no game bytes."""
import sys
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
import test_marco_xp3 as fixtures
from plugins.vn_kirikiri import locale_xp3 as loc
from plugins.vn_kirikiri import marco_shared
from plugins.vn_kirikiri.archive import CHAIN_VARIANT, XP3ArchiveCodec
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png
from test_marco_pimg import _sample

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
try:
    import xp3_pimg_groups as cli
finally:
    sys.path.pop(0)


def _stock(tmp_path, monkeypatch, variant='marco-patch', *, sample=None):
    title, edition = variant.split('-')
    template = cli._SLOTS[variant]
    monkeypatch.setattr(fixtures, '_psb', lambda _: _sample() if sample is None else sample)
    raw, _, body = fixtures.archive(monkeypatch)
    raw = raw.replace('demo.scn'.encode('utf-16-le'), 'art.pimg'.encode('utf-16-le'))
    signature = XP3ArchiveCodec()._native_metadata(BytesIO(raw), variant=CHAIN_VARIANT)[2].hex()
    slot = replace(template, size=len(raw), count=3, signature=signature, digest=sha256(raw).hexdigest())
    assert slot.title == title and slot.path == edition + '.xp3' and slot.locale == edition + '-shared'
    if title == 'nora':
        monkeypatch.setattr(loc, '_NORA_GROUPS', slot)
    else:
        monkeypatch.setattr(loc, '_MARCO_GROUPS', (slot,))
    monkeypatch.setattr(loc, 'VARIANTS', {slot.variant: slot})
    monkeypatch.setitem(cli._SLOTS, variant, slot)
    game = tmp_path / 'game'
    game.mkdir()
    (game / slot.path).write_bytes(raw)
    return game, slot, raw, body


_PIXELS = bytes([5, 6, 40, 100]) * (32 * 4)


def _session(tmp_path, *answers, png=None, tamper=None):
    steps = iter(answers)

    def ask(prompt):
        answer = next(steps)
        if 'READY' in prompt:
            target, = tmp_path.glob('PIMG-edit-*/editing.png')
            assert decode_png_rgba(target.read_bytes()) == (32, 4, bytes(512))
            if png is not None:
                target.write_bytes(png)
        if tamper is not None:
            tamper(prompt)
        return answer

    return ask


@pytest.mark.parametrize('variant', ['marco-patch', 'marco-others', 'marco-data', 'nora-data'])
@pytest.mark.parametrize('signed', [True, False])
def test_one_confirmed_block_and_native_reopen(tmp_path, monkeypatch, variant, signed):
    game, slot, raw, initial = _stock(tmp_path, monkeypatch, variant)
    sig = game / (slot.path + '.sig')
    if signed:
        sig.write_bytes(b'original')
    answer = 'SAVE UNSIGNED' if signed else 'SAVE'
    png = encode_rgba_png(32, 4, _PIXELS)
    ask = _session(tmp_path, '1 1', 'EXPORT', 'READY', 'ALL 2', answer, png=png)
    log = []
    output, report = cli.run(game, tmp_path, variant, ask=ask, show=log.append)
    assert report['verified'] and report['signed_source'] == signed
    assert report['owner'] == 1 and report['slot'] == 1 and report['aliases'] == (4,)
    assert report['groups'] == 1 and report['uses'] == report['retained'] == 2
    assert sum('Owner 1. All alias layers (zero-based): 4.' in line for line in log) == 2
    assert output.name == slot.path and output.parent.parent == tmp_path
    assert list(output.parent.iterdir()) == [output] and output.parent.name.startswith('PIMG-review-')
    assert (game / slot.path).read_bytes() == raw
    assert sig.read_bytes() == b'original' if signed else not sig.exists()
    assert report['source'] == report['no_op'] == sha256(raw).hexdigest()
    assert report['output'] == sha256(output.read_bytes()).hexdigest() != report['source']
    assert report['edited_png'] == sha256(png).hexdigest()
    assert report['rgba'] == sha256(_PIXELS).hexdigest()
    codec = XP3ArchiveCodec()
    cfg = {'variant': slot.variant}
    with output.open('rb') as f, BytesIO() as data:
        idx = codec.inspect(f, cfg)
        codec.read_member(f, idx, 'member-000001', data, cfg)
        rebuilt = data.getvalue()
        assert report['output_pimg'] == sha256(rebuilt).hexdigest()
        assert report['input_pimg'] == sha256(initial).hexdigest()
        group, = marco_shared.groups(rebuilt)
        assert marco_shared.read(rebuilt, group).pixels == _PIXELS
        layout = marco_shared.pimg_layers.inspect(initial)
        new = marco_shared.pimg_layers.inspect(rebuilt)
        assert layout.links == new.links and layout.editable == new.editable == (0, 2)
        for i in (0, 2, 3):
            a, b = layout.spans[i]
            c, d = new.spans[i]
            assert initial[a:b] == rebuilt[c:d]
    with pytest.raises(ValueError):
        cli.run(output.parent, tmp_path, variant, ask=lambda _: '', show=lambda _: None)


@pytest.mark.parametrize('answers', [
    ('',), ('1 9', '2 1', '-2 9', 'bad', '1', ''),
    ('1 1', 'NO'), ('1 1', 'EXPORT', ''), ('1 1', 'EXPORT', 'READY', 'ALL 1'),
    ('1 1', 'EXPORT', 'READY', 'YES'), ('1 1', 'EXPORT', 'READY', 'ALL 2', ''),
    ('1 1', 'EXPORT', 'READY', 'ALL 2', 'SAVE'),
])
def test_signed_requires_every_consent(tmp_path, monkeypatch, answers):
    game, slot, raw, _ = _stock(tmp_path, monkeypatch)
    (game / 'patch.sig').write_bytes(b'test')
    ask = _session(tmp_path, *answers, png=encode_rgba_png(32, 4, _PIXELS))
    path, report = cli.run(game, tmp_path, 'marco-patch', ask=ask, show=lambda _: None)
    assert path is None and not report['verified']
    assert not list(tmp_path.glob('PIMG-review-*'))
    if 'EXPORT' not in answers:
        assert list(tmp_path.iterdir()) == [game]
    assert (game / slot.path).read_bytes() == raw and (game / 'patch.sig').read_bytes() == b'test'


@pytest.mark.parametrize('consent', ['ALL 2', 'ALL 3'])
def test_multiple_groups_require_every_alias(tmp_path, monkeypatch, consent):
    # Redirect the last synthetic alias to layer 2, leaving two shared groups
    # and one independent editable layer. Both aliases must be acknowledged.
    sample = _sample(no_direct=True)
    assert sample.count(b'\x15\x00\x05\x03') == 1
    sample = sample.replace(b'\x15\x00\x05\x03', b'\x15\x00\x05\x02')
    game, slot, stock, _ = _stock(tmp_path, monkeypatch, sample=sample)
    ask = _session(tmp_path, '1 1', 'EXPORT', 'READY', consent, 'SAVE', png=encode_rgba_png(32, 4, _PIXELS))
    log = []
    path, report = cli.run(game, tmp_path, 'marco-patch', ask=ask, show=log.append)
    assert (game / slot.path).read_bytes() == stock
    assert report['groups'] == 2
    assert sum('Owner 1. All alias layers (zero-based): 4, 8.' in s for s in log) == 2
    if consent == 'ALL 2':
        assert path is None and not report['verified'] and not list(tmp_path.glob('PIMG-review-*'))
        return
    assert report['aliases'] == (4, 8) and report['uses'] == 3 and report['verified']
    codec = XP3ArchiveCodec()
    cfg = {'variant': slot.variant}
    with path.open('rb') as src, BytesIO() as data:
        idx = codec.inspect(src, cfg)
        codec.read_member(src, idx, 'member-000001', data, cfg)
        raw = data.getvalue()
        independent, chosen = marco_shared.groups(raw)
        assert marco_shared.read(raw, independent).pixels == bytes(512)
        assert marco_shared.read(raw, chosen).pixels == _PIXELS


def test_invalid_all_shared_layout_is_rejected_before_export(tmp_path, monkeypatch):
    game, _, _, _ = _stock(tmp_path, monkeypatch, sample=_sample(no_direct=True))
    with pytest.raises(GameAssetError):
        cli.run(game, tmp_path, 'marco-patch', ask=_session(tmp_path), show=lambda _: None)
    assert list(tmp_path.iterdir()) == [game]


def test_unchanged_pixels_no_archive(tmp_path, monkeypatch):
    game, _, _, _ = _stock(tmp_path, monkeypatch)
    ask = _session(tmp_path, '1 1', 'EXPORT', 'READY')
    path, report = cli.run(game, tmp_path, 'marco-patch', ask=ask, show=lambda _: None)
    assert path is None and not report['verified']
    assert not list(tmp_path.glob('PIMG-review-*'))


@pytest.mark.parametrize('png', [b'bad', encode_rgba_png(1, 1, bytes(4)),
                                 encode_rgba_png(32, 4, _PIXELS) + b'unexpected'])
def test_bad_png(tmp_path, monkeypatch, png):
    game, _, _, _ = _stock(tmp_path, monkeypatch)
    ask = _session(tmp_path, '1 1', 'EXPORT', 'READY', png=png)
    with pytest.raises((ValueError, GameAssetError)):
        cli.run(game, tmp_path, 'marco-patch', ask=ask, show=lambda _: None)
    assert not list(tmp_path.glob('PIMG-review-*'))


@pytest.mark.parametrize('where', ['png', 'signature'])
def test_revalidate_inputs_before_write(tmp_path, monkeypatch, where):
    game, _, _, _ = _stock(tmp_path, monkeypatch)

    def tamper(prompt):
        if 'SAVE' in prompt:
            if where == 'png':
                target, = tmp_path.glob('PIMG-edit-*/editing.png')
                target.write_bytes(encode_rgba_png(32, 4, bytes(512)))
            else:
                (game / 'patch.sig').write_bytes(b'new')

    ask = _session(tmp_path, '1 1', 'EXPORT', 'READY', 'ALL 2', 'SAVE',
                   png=encode_rgba_png(32, 4, _PIXELS), tamper=tamper)
    with pytest.raises(ValueError):
        cli.run(game, tmp_path, 'marco-patch', ask=ask, show=lambda _: None)
    assert not list(tmp_path.glob('PIMG-review-*'))


def test_bad_stock_and_invalid_paths(tmp_path, monkeypatch):
    game, slot, raw, _ = _stock(tmp_path, monkeypatch)
    (game / slot.path).write_bytes(raw[:70] + b'q' + raw[71:])
    child = game / 'child'
    child.mkdir()
    for path in (game, child, child / '..', Path('child'), tmp_path):
        with pytest.raises((ValueError, GameAssetError)):
            cli.run(game, path, 'marco-patch', ask=_session(tmp_path), show=lambda _: None)
    assert list(tmp_path.iterdir()) == [game]


def test_refuse_collision(tmp_path, monkeypatch):
    game, _, _, _ = _stock(tmp_path, monkeypatch)
    monkeypatch.setattr(cli.secrets, 'token_hex', lambda _: 'fixed')
    existing = tmp_path / 'PIMG-edit-fixed'
    existing.mkdir()
    (existing / 'editing.png').write_bytes(b'protected')
    with pytest.raises(OSError):
        cli.run(game, tmp_path, 'marco-patch', ask=_session(tmp_path, '1 1', 'EXPORT'), show=lambda _: None)
    assert (existing / 'editing.png').read_bytes() == b'protected'


def test_detect_damage_on_reopen(tmp_path, monkeypatch):
    game, slot, raw, _ = _stock(tmp_path, monkeypatch)
    verify = cli._verify

    def corrupt(out, *args):
        path = out / slot.path
        body = path.read_bytes()
        path.write_bytes(body[:-1] + bytes([body[-1] ^ 1]))
        return verify(out, *args)

    monkeypatch.setattr(cli, '_verify', corrupt)
    ask = _session(tmp_path, '1 1', 'EXPORT', 'READY', 'ALL 2', 'SAVE', png=encode_rgba_png(32, 4, _PIXELS))
    log = []
    with pytest.raises(ValueError):
        cli.run(game, tmp_path, 'marco-patch', ask=ask, show=log.append)
    assert not any(line.startswith('Verified') for line in log)
    assert (game / slot.path).read_bytes() == raw


def test_interactive_terminal_required(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, 'argv', ['test', str(tmp_path), str(tmp_path), '--archive', 'marco-patch'])
    monkeypatch.setattr(sys, 'stdin', SimpleNamespace(isatty=lambda: False))
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
