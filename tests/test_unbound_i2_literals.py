"""Owned I2 fixtures: literal edits preserve opaque controls and other slots."""
from dataclasses import replace
import pytest

from scriptneko.sdk import FormatError
from tests.test_unbound_i2_policy import fixture, string
from plugins.vn_unity_container.unbound_i2_policy import parse as native_parse
from plugins.vn_unity_container.unbound_i2_literals import UnboundI2Literals, VARIANT

CONFIG = {'variant': VARIANT}


def owned(text):
    return fixture().replace(string('Hello'), string(text), 1)


def test_all_literals_grow_while_markup_variables_layout_and_other_slots_stay_exact():
    text = '  Hello {b}world{/b}<br> {$OwnedVariable}\r\nNext {w=0.5}line  '
    raw = owned(text)
    codec = UnboundI2Literals()
    document = codec.parse(raw, CONFIG)
    assert codec.render(document, {}, CONFIG) == raw
    changes = {unit.key: unit.source + ' changed' for unit in document.units}
    output = codec.render(document, changes, CONFIG)
    fresh = codec.parse(output, CONFIG)
    assert [u.source for u in fresh.units] == [changes[u.key] for u in document.units]
    assert native_parse(output).terms[0].text == (
        '  Hello changed {b}world changed{/b}<br> {$OwnedVariable}\r\nNext changed {w=0.5}line changed  ')
    assert string('Witaj') in output and string('Drugi') in output and string('Świat') in output


@pytest.mark.parametrize('target', ['{wait}', '<b>new</b>', '{$Other}', 'line\nline', ' edge ', '', '\ud800'])
def test_targets_cannot_change_source_controls_or_layout(target):
    codec = UnboundI2Literals()
    document = codec.parse(owned('Hello {b}world{/b}'), CONFIG)
    with pytest.raises(FormatError):
        codec.render(document, {document.units[0].key: target}, CONFIG)


def test_snapshot_and_unknown_key_are_rejected():
    codec = UnboundI2Literals()
    document = codec.parse(owned('Hello {b}world{/b}'), CONFIG)
    changed = replace(document, units=(replace(document.units[0], speaker='Forged'), *document.units[1:]))
    with pytest.raises(FormatError):
        codec.render(changed, {}, CONFIG)
    with pytest.raises(FormatError):
        codec.render(document, {'missing': 'Owned'}, CONFIG)


def test_nonempty_control_only_fields_have_no_editable_literal():
    codec = UnboundI2Literals()
    document = codec.parse(owned(' {b}{/b}<br> {$OwnedVariable}\n'), CONFIG)
    assert all(not unit.key.startswith('term-000000/') for unit in document.units)
    assert codec.render(document, {}, CONFIG) == document.raw
