# SPDX-License-Identifier: GPL-3.0-only
"""Only JA lines corroborated by the same voiced rows in multilingual Nora PSBs.

This member has no language table. Four rows share exact text, actor,
voice metadata, auxiliary fields and pause positions with three JA rows.
The other fourteen rows have no such source and must stay byte-for-byte
unchanged as values. Matching is evidence, not a request to edit both files.
"""
from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
from json import JSONEncoder

from scriptneko.sdk import Document, FormatError

from . import nora_single, psb_plain

VARIANT = 'nora-matched-ja-v1'
# Non-dialogue structure, including *all* text fields outside the four
# corroborated rows. These coordinates refer only to this pinned document.
_LAYOUT = 'fddcde8bf7972e6dcec34b7115a6df482b8e0a853222ae8738b3c1d7f85537fd'
# (scene, row): (first segment, exclusive end) in the single-track parser.
_RANGES = {(0, 1): (1, 2), (0, 2): (2, 3), (1, 1): (5, 8), (1, 3): (9, 12)}


@dataclass(frozen=True)
class _State:
    digest: str


def config():
    return {'variant': VARIANT, 'locale': 'ja'}


def validate_config(settings):
    if not isinstance(settings, Mapping):
        raise FormatError('config', 'Expected the reviewed Nora JA matches')
    accepted = {}
    for key in settings:
        if type(key) is not str or key not in ('variant', 'locale') or key in accepted:
            raise FormatError('config', 'Unexpected Nora match configuration')
        value = settings[key]
        if type(value) is not str or value != config()[key]:
            raise FormatError('config', 'Only confirmed Japanese matches are available')
        accepted[key] = value
    if accepted != config():
        raise FormatError('config', 'Missing Nora match configuration')


def _require(ok):
    if not ok:
        raise FormatError('structure', 'Unconfirmed Nora single-track row or speaker')


def _shape(raw):
    root = psb_plain.parse(raw).root
    for scene, row in _RANGES:
        cell = root['scenes'][scene]['texts'][row]
        cell[2] = None
        if len(cell) == 9:
            cell[7] = cell[8] = None
    size = 0
    digest = sha256()
    for token in JSONEncoder(sort_keys=True, separators=(',', ':'), allow_nan=False).iterencode(root):
        size += len(token)
        _require(size <= 1024**2)
        digest.update(token.encode('ascii'))
    return digest.hexdigest()


def parse(raw, config):
    validate_config(config)
    _require(type(raw) is bytes and 0 < len(raw) <= 1024**2)
    all_rows = nora_single.parse(raw, nora_single.config())
    _require(_shape(raw) == _LAYOUT)
    units = []
    for path, first, end in all_rows.state.groups:
        expected = _RANGES.get((path[1], path[3]))
        if expected is None:
            continue
        _require((first, end) == expected)
        for unit in all_rows.units[first:end]:
            _require(bool(unit.speaker))
            units.append(replace(unit, order=len(units)))
    _require(len(units) == 8)
    return Document(all_rows.format_id, raw, tuple(units), _State(sha256(raw).hexdigest()))


def render(doc, translations, config):
    if type(doc) is not Document or not isinstance(translations, Mapping):
        raise FormatError('snapshot', 'Expected a reviewed Nora dialogue subset')
    checked = parse(doc.raw, config)
    if type(doc.api_version) is not int or doc != checked or type(doc.state) is not _State or doc.state != checked.state:
        raise FormatError('snapshot', 'The reviewed Nora dialogue subset changed')
    keys = {u.key for u in checked.units}
    edits = {}
    for key in translations:
        if type(key) is not str or key not in keys or key in edits:
            raise FormatError('unknown_key', 'Only the confirmed Nora JA matches can be edited')
        edits[key] = translations[key]
    if type(doc.api_version) is not int or doc != checked or type(doc.state) is not _State or doc.state != checked.state:
        raise FormatError('snapshot', 'The reviewed Nora dialogue subset changed during capture')
    native = nora_single.parse(checked.raw, nora_single.config())
    output = nora_single.render(native, edits, nora_single.config())
    if output != checked.raw:
        fresh = parse(output, config)
        _require(fresh.units == tuple(replace(u, source=edits.get(u.key, u.source)) for u in checked.units))
    return output
