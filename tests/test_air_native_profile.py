# SPDX-License-Identifier: GPL-3.0-only
import pytest
from scriptneko.sdk import FormatError
from plugins.vn_luca.loopers_dialogue import records, HEADER
from plugins.vn_luca.voice_dialogue import air_editable


def test_air_marker_is_narrowly_scoped():
    marker = HEADER.pack(4, 137, 0)
    assert records(marker, air=True)[0].opcode == 137
    with pytest.raises(FormatError):
        records(marker)
    for raw in (HEADER.pack(6, 137, 0) + b'xx', HEADER.pack(4, 138, 0), HEADER.pack(4, 137, 1)):
        with pytest.raises(FormatError):
            records(raw, air=True)


def test_air_preserves_line_controls():
    assert air_editable('one$ntwo', 'A$nB')
    assert not air_editable('one$ntwo', 'AB')
    assert not air_editable('one', 'A$nB')

