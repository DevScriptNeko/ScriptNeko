# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic source-role projection, without any commercial game files."""

from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from struct import pack

import pytest

from plugins.vn_yox_plain.sce import MAGIC
from plugins.vn_yox_plain.source_roles import EDGES, FORMAT, SourceRoles, code_pin
from scriptneko.sdk import FormatError
from tests.profile_paths import plugin_path


def config():
    plugins = Path(__file__).resolve().parents[1] / 'plugins'
    root = plugin_path(plugins, 'profile_musicus_localization')
    profiles = json.loads((root / 'profiles.json').read_bytes())['profiles']
    return next(rule['codec']['config'] for profile in profiles for source in profile['sources']
                for rule in source['rules'] if rule.get('codec', {}).get('codec_id') == FORMAT)


def script():
    def line(group, clip, slot):
        args = b'\x05' + b''.join(pack('<BI', 1, n) for n in (group, clip, 0xffffffff))
        return args + b'\x01' + pack('<BI', 1, 147) + b'\x3f' + pack('<BI', 64, slot)
    code = line(4, 33, 0) + line(30, 34, 1) + line(30, 35, 2) + b'\x0d'
    strings = [b'First@P\0', b'Second@P\0', b'Third@P\0']
    offsets = b''.join(pack('<I', len(b''.join(strings[:i]))) for i in range(len(strings)))
    pool = b''.join(strings)
    return MAGIC + pack('<III', len(code), len(pool), len(offsets)) + bytes(28) + code + pool + offsets


def test_musicus_unidentified_group_is_metadata_only():
    fmt, cfg = SourceRoles(), config()
    doc = fmt.parse(script(), cfg)
    a, b, c = doc.units
    assert a.speaker == cfg['display_names']['04']
    assert b.speaker is None and c.speaker is None
    assert doc.state[-1] == ('MOB/UNI', (b.key, c.key))
    assert fmt.render(doc, {}, cfg) == script()
    with pytest.raises(FormatError):
        fmt.render(replace(doc, units=(a, replace(b, speaker='Fake'), c)), {}, cfg)
    cfg['display_names']['04'] = 'Wrong'
    with pytest.raises(FormatError):
        fmt.parse(script(), cfg)


def test_musicus_primary_role_survives_two_edits_but_rejects_changed_evidence(monkeypatch):
    fmt, cfg = SourceRoles(), config()
    stock = fmt.parse(script(), cfg)
    text = stock.state[0]
    pin = code_pin(text)
    pos = int(stock.units[1].key[4:], 16)
    row = (pos, 1, 'MOB/UNI', 'QA speaker')
    monkeypatch.setitem(EDGES, pin, (3, sha256(text.pool).hexdigest(), (row,)))
    doc = fmt.parse(script(), cfg)
    for replacement in ('Edited@P', 'Edited again@P'):
        raw = fmt.render(doc, {stock.units[1].key: replacement}, cfg)
        doc = fmt.parse(raw, cfg)
        assert doc.units[1].source == replacement and doc.units[1].speaker == 'QA speaker'
        assert doc.units[2].speaker is None
    with pytest.raises(FormatError):
        fmt.parse(raw.replace(b'Second', b'Change'), cfg)
    other = bytearray(script())
    other[48 + pos + 2] = 2
    with pytest.raises(FormatError):
        fmt.parse(bytes(other), cfg)
