# SPDX-License-Identifier: GPL-3.0-only
from codecs import BOM_UTF16_LE
from dataclasses import replace
from unittest.mock import patch

import pytest

from plugins.vn_kirikiri import kag_attributes as attrs
from plugins.vn_kirikiri.scenario import KagScenario
from scriptneko.sdk import FormatError
from scriptneko.vn_auto import kiri_kag

CFG = {'variant': 'kag-unicode-v1', 'dialect': 'cicadas'}
TEXT = ('[ps s=picture n=花]Before[exruby ruby=ya,ma text=山,田]After[pe]\r\n'
        '[ps s=picture n=空][exruby ruby=umi text=海][pe]\r\n'
        '[ps]Alone[pe]\r\n'
        '[endtitle text="Original end"]\r\n')


@pytest.fixture
def pinned(monkeypatch):
    with patch.object(attrs, '_LAYOUTS') as layouts:
        layouts.__contains__.return_value = True
        digest = attrs.parse(TEXT.encode('cp932'), attrs.config()).state.layout
    monkeypatch.setattr(attrs, '_LAYOUTS', frozenset((digest,)))
    return KagScenario()


@pytest.mark.parametrize('wide', [False, True])
def test_mixed_fields_keep_their_actual_order_and_speaker(pinned, wide):
    raw = BOM_UTF16_LE + TEXT.encode('utf-16-le') if wide else TEXT.encode('cp932')
    doc = pinned.parse(raw, CFG)
    assert [u.source for u in doc.units] == ['Before', '山,田', 'ya,ma', 'After', '海', 'umi', 'Alone', 'Original end']
    assert [u.speaker for u in doc.units] == ['花'] * 4 + ['空'] * 2 + [None, None]
    assert [u.order for u in doc.units] == list(range(8))
    assert pinned.render(doc, {u.key: u.source for u in doc.units}, CFG) == raw
    for changes in ({0: 'Longer text here', 3: 'x'}, {1: 'Łó,dź'}, {2: 'İz,mir'},
                    {1: 'Łódź', 2: 'İzmir', 7: 'Koniec ą'}, {4: 'Sea', 5: 'sea'},
                    {0: 'Długi tekst ze znakiem [', 1: 'Dwa', 2: 'İki', 7: 'Koniec.'}):
        edits = {doc.units[n].key: value for n, value in changes.items()}
        after = pinned.render(doc, edits, CFG)
        assert after != raw
        fresh = pinned.parse(after, CFG)
        assert fresh.units == tuple(replace(u, source=edits.get(u.key, u.source)) for u in doc.units)
        assert pinned.render(fresh, {}, CFG) == after
        assert pinned.render(doc, dict(reversed(list(edits.items()))), CFG) == after
    assert pinned.render(doc, {'exruby-1-0-text': 'Łó,dź'}, CFG).startswith(BOM_UTF16_LE)


def test_combined_fields_are_opt_in_and_reject_mismatches(pinned):
    raw = TEXT.encode('cp932')
    a = next(o for o in kiri_kag._ARCHIVES if o.variant == 'plain-natsusemi-ja-v1')
    assert kiri_kag.binding(a, 'demo.ks', raw).config == CFG
    assert kiri_kag.binding(a, 'other.ks', b'hello').config['dialect'] == 'plain'
    legacy = dict(CFG, dialect='roles')
    assert len(pinned.parse(raw, legacy).units) == 3
    doc = pinned.parse(raw, CFG)
    for edits in ({'exruby-1-0-text': 'One'}, {'exruby-1-0-ruby': 'hi there'},
                  {'endtitle-4': '"][jump target=x]'}, {'fake': 'one'}, {'endtitle-4': ''}):
        with pytest.raises(FormatError):
            pinned.render(doc, edits, CFG)
    with pytest.raises(FormatError):
        pinned.parse(raw.replace(b's=picture', b's=other'), CFG)
    with pytest.raises(FormatError):
        pinned.render(replace(doc, units=doc.units[1:]), {}, CFG)
    with pytest.raises(FormatError):
        pinned.render(doc, {}, legacy)
