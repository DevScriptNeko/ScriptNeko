# SPDX-License-Identifier: GPL-3.0-only
"""Owned text: translating a slot must not extend an adjacent native variable."""
import pytest
from plugins.vn_ponscripter.scenario import UminekoWHScenario, LITERAL_HASH_CONFIG
from scriptneko.sdk import FormatError


def test_native_variable_boundary_is_preserved_or_refused():
    raw = '*define\ntextgosub *owned_handler\nlangen^%owned「Own text」^\\\n'.encode()
    codec = UminekoWHScenario()
    document = codec.parse(raw, LITERAL_HASH_CONFIG)
    assert len(document.units) == 1
    key = document.units[0].key
    with pytest.raises(FormatError, match='control structure'):
        codec.render(document, {key: 'Ascii identifier'}, LITERAL_HASH_CONFIG)
    output = codec.render(document, {key: 'Żółw checked Ż'}, LITERAL_HASH_CONFIG)
    assert b'%owned' in output
    fresh = codec.parse(output, LITERAL_HASH_CONFIG)
    assert [(unit.key, unit.source) for unit in fresh.units] == [(key, 'Żółw checked Ż')]
