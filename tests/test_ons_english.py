# SPDX-License-Identifier: GPL-3.0-only
"""Original synthetic English ONS scripts, no game data."""
import pytest
from scriptneko.sdk import FormatError
from plugins.vn_ons_english.plugin import FestivalScript


@pytest.mark.parametrize('edition', ['plain-song', 'christmas-special'])
def test_variable_label_is_local_and_controls_survive(edition):
    codec = FestivalScript()
    config = {'edition': edition}
    raw = b'mov $1,"Kai"\r\n$1\r\n; note\r\n`Hello@\r\n`Sky\\\r\n'
    doc = codec.parse(raw, config)
    assert [(u.source, u.speaker or '') for u in doc.units] == [('Hello', 'Kai'), ('Sky', '')]
    assert codec.render(doc, {}, config) == raw
    assert codec.render(doc, {doc.units[0].key: 'Hi'}, config) == raw.replace(b'Hello', b'Hi')
    for bad in ['bad@', 'line\nreturn', 'bad\\', 'bad`', '!w666test']:
        with pytest.raises(FormatError):
            codec.render(doc, {doc.units[0].key: bad}, config)


def test_literal_name_only_in_pinned_slot():
    codec = FestivalScript()
    config = {'edition': 'bottom-of-heart'}
    raw = b'`Kai: Test@\n' + b'\n'*229 + b'`Kai: Test@\n'
    doc = codec.parse(raw, config)
    assert not doc.units[0].speaker
    assert doc.units[1].speaker == 'Kai'
    assert codec.render(doc, {doc.units[1].key:'OK'}, config).endswith(b'`Kai: OK@\n')


def test_label_multiline_choice_and_change_log():
    config = {'edition': 'flood-of-tears'}
    codec = FestivalScript()
    raw = b'*define\r\n`Kai\r\n`"Hi"@\r\nselect\r\n"`Up",*u,\r\n"`Down",*d\r\n'
    doc = codec.parse(raw, config)
    assert len(doc.units) == 3 and doc.units[0].speaker == 'Kai'
    assert codec.render(doc, {}, config) == raw
    changed = codec.render(doc, {doc.units[1].key:'Left'}, config)
    assert changed.startswith(b'; ScriptNeko PFSL modifications ')
    assert b'; before 5570\r\n; after 4c656674' in changed
    assert changed.endswith(raw.replace(b'Up', b'Left'))
    new = codec.parse(changed, config)
    assert new.units[1].source == 'Left' and new.units[0] == doc.units[0]
    assert codec.render(new, {}, config) == changed
    with pytest.raises(FormatError):
        codec.render(doc, {doc.units[1].key:'"bad'}, config)
    with pytest.raises(FormatError):
        codec.parse(raw.rsplit(b'\r\n', 2)[0], config)


def test_visions_controls_and_explicit_attribution():
    codec = FestivalScript()
    cfg = {'edition': 'visions-other-side'}
    raw = b'*define\r\n'+b'\r\n'*729+b'\x60  "Left!w200 right"@\r\n\x60Next@\r\n'
    doc = codec.parse(raw,cfg)
    assert doc.units[0].speaker == 'Fishman' and not doc.units[1].speaker
    with pytest.raises(FormatError):
        codec.render(doc, {doc.units[0].key: 'No pause'},cfg)
    changed = codec.render(doc, {doc.units[0].key: 'One!w200 two'},cfg)
    assert codec.parse(changed,cfg).units[0].speaker == 'Fishman'


def test_bird_afterword_card_and_compact_select():
    codec = FestivalScript()
    cfg = {'edition': 'poor-little-bird'}
    raw = b'*define\n'+b'\n'*644+b'\x60Eno\n; note\n\n\x60"Hi"@\nselect"\x60Go",*go,"\x60Stop",*stop\n'
    doc = codec.parse(raw,cfg)
    assert len(doc.units) == 3 and doc.units[0].speaker == 'Eno'
    assert codec.render(doc,{doc.units[2].key:'Exit'},cfg) == raw.replace(b'Stop',b'Exit')
