# SPDX-License-Identifier: GPL-3.0-only
from hashlib import sha256

import pytest

from plugins.vn_kirikiri import kag_ioce, kag_unicode, kag_wrap
from scriptneko.sdk import FormatError
from scriptneko.vn_auto import kiri_kag

MENU = {'variant': 'kag-unicode-v1', 'dialect': 'io-ja-first'}
POST = {'variant': 'kag-unicode-v1', 'dialect': 'io-en-postscript'}


@pytest.fixture
def menu(monkeypatch):
    header = '@gvolmenu name="'
    footer = '(&S)" control="0" skip=5\r\n'
    layout = header + '\0' + footer
    monkeypatch.setitem(kag_ioce._LAYOUTS, 'ja-first',
                        (sha256(layout.encode()).hexdigest(), ((1, len(header), 4),)))
    return (header + 'Volume' + footer).encode()


def test_literal_rewrites_only_body(menu):
    doc = kag_unicode.parse(menu, MENU)
    assert [(u.key, u.source, u.speaker) for u in doc.units] == [('io-1', 'Volume', None)]
    assert kag_unicode.render(doc, {'io-1': 'Volume'}, MENU) == menu
    assert kag_unicode.render(doc, {'io-1': 'Sound'}, MENU) == menu.replace(b'Volume', b'Sound')
    edited = kag_unicode.render(doc, {'io-1': 'Dźwięk'}, MENU)
    assert edited == b'\xff\xfe' + menu.decode().replace('Volume', 'Dźwięk').encode('utf-16-le')
    assert kag_unicode.parse(edited, MENU).units[0].source == 'Dźwięk'


@pytest.mark.parametrize('bad', [
    '', ' x', 'x\n', 'x"*', 'x\\', 'x[r]', 'x&Y', 'x%1', '$y', '{x}', 'a\x60', 'x;', 'x@', 'x'*129,
])
def test_bad_ui_literal(menu, bad):
    with pytest.raises(FormatError):
        kag_unicode.render(kag_unicode.parse(menu, MENU), {'io-1': bad}, MENU)


def test_control_change_or_other_edition_rejected(menu):
    with pytest.raises(FormatError):
        kag_unicode.parse(menu.replace(b'&S', b'&X'), MENU)
    with pytest.raises(FormatError):
        kag_unicode.parse(menu.replace(b'skip=5', b'skip=6'), MENU)
    with pytest.raises(FormatError):
        kag_unicode.parse(menu, dict(MENU, dialect='io-en-first'))


def test_literal_escaped_title(monkeypatch):
    title = ' [[ExampleTitle]'
    line = '[wrap text="Read"]Read [wrap text="once"]once' + title + '[wrap text="."].'
    text = line + ('[l][wrap text="Word"]Word' * 33) + '[p]'
    mask = '\0' + title + '\0' + ('[l]\0' * 33) + '[p]'
    monkeypatch.setattr(kag_ioce, '_POST', sha256(mask.encode()).hexdigest())
    raw = text.encode()
    old = kag_wrap.parse(raw, kag_wrap.config())
    doc = kag_unicode.parse(raw, POST)
    assert old.units[0].source == 'Read'
    assert doc.units[0].source == 'Read once'
    assert [u.key for u in old.units] == [u.key for u in doc.units]
    assert kag_unicode.render(doc, {}, POST) == raw
    for target in ('Go', 'Read more now', 'Zobacz także'):
        edits = {doc.units[0].key: target}
        edited = kag_unicode.render(doc, edits, POST)
        assert kag_unicode.parse(edited, POST).units[0].source == target
        enc = 'utf-16' if edited.startswith(b'\xff\xfe') else 'cp932'
        assert edited.decode(enc).count(title) == 1
    with pytest.raises(FormatError):
        kag_unicode.parse(raw.replace(b'Title', b'Other'), POST)
    with pytest.raises(FormatError):
        kag_unicode.render(doc, {doc.units[0].key: 'Cut [r]'}, POST)


def test_io_member_allowlist():
    for edition in kiri_kag._ARCHIVES:
        fields = kiri_kag.io_fields(edition)
        if fields:
            for name in fields:
                assert kiri_kag.binding(edition, name, b'wrong edition') is None
            assert len(fields) == (7 if edition.locale == 'ja' else 5)
    assert sum(bool(kiri_kag.io_fields(e)) for e in kiri_kag._ARCHIVES) == 2
