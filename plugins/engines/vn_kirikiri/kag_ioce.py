# SPDX-License-Identifier: GPL-3.0-only
"""Static KAG menu literals. No expressions are evaluated.

Hash the entire decoded file with one NUL for each editable body. Keep
shortcuts, delimiters, conditions, control IDs and inactive branches fixed.
"""
from dataclasses import replace
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit

from . import kag_menus, kag_wrap

# Physical line (one-based), column (zero-based), immutable suffix length.
_LAYOUTS = {
    'ja-afterinit': ('28c3672b86a07436c67104c7ab7a5a3fe2fe0622b9ec9ba884a2364cd0ab5fba', (
        (13, 70, 0), (14, 70, 0), (15, 70, 0), (16, 70, 0), (21, 27, 4), (25, 27, 4),
        (30, 27, 4),
    )),
    'ja-first': ('2416fcb5832ea516b690626943b8ae2a702d2b894312e1e2f126b2bb13d10a18', (
        (30, 17, 4), (31, 17, 4),
    )),
    'ja-gvolume2': ('8555a3d20ff483768b89a8ab70dbb0b9e04944d0df2c3bc3022ecd938b185412', (
        (52, 61, 4), (115, 32, 4),
    )),
    'ja-historylayer': ('b09134751d3614686cd01e6058da4575e1f5bc83ae4d5197fa68d29b39696bf9', (
        (283, 31, 1), (291, 30, 2), (304, 27, 0),
    )),
    'ja-mainwindow': ('74163205865beb1e3398f7eb69e676a1249802eb68c7ad6e3c31a365af3c1d65', (
        (474, 31, 0), (2017, 25, 0),
    )),
    'ja-menus': ('54566fa7ced39bbd989d417ca6f629b1e1990f0b5b5ff643f4e7ad70f5fa6d63', (
        (8, 51, 4), (13, 66, 4), (17, 25, 4), (49, 61, 4), (52, 64, 4), (57, 59, 4),
        (59, 54, 4), (61, 62, 4), (63, 66, 4), (66, 64, 4), (69, 66, 4), (72, 64, 4),
        (122, 52, 4), (124, 65, 4), (126, 67, 4), (129, 49, 4), (133, 63, 8),
    )),
    'ja-yesnodialog': ('1bb1ef672fd36fc8da58bdd1e8ab36d3412c0f595874e1631b693f512fb5e8de', (
        (72, 23, 0), (82, 22, 0), (129, 38, 0),
    )),
    'en-first': ('93ca7ca46efdb059fcd239d1c616979b7f15a7b9233dc8c5ba53e6d67fd7a3a2', (
        (13, 31, 0), (14, 32, 0), (15, 32, 0), (16, 32, 0), (17, 27, 4),
    )),
    'en-mainwindow': ('3b8d85ccb86467f1d243b1644e1ba8bc26c06b0b8c4cce1af2521ba5013a614b', (
        (474, 31, 0), (1511, 22, 1), (1538, 22, 1), (2018, 25, 0),
    )),
    'en-menus': ('5ab5a9337b7aa0b449493a9c852c6a37cb338f4e8ac53f952a62d07361ac8363', (
        (8, 51, 4), (13, 66, 4), (17, 25, 4), (49, 61, 4), (52, 64, 4), (57, 59, 4),
        (59, 54, 4), (61, 62, 4), (63, 66, 4), (66, 64, 4), (69, 66, 4), (72, 64, 4),
        (118, 53, 4), (119, 51, 4), (122, 52, 4), (124, 65, 4), (126, 67, 4), (129, 49, 4),
        (133, 63, 8),
    )),
    'en-yesnodialog': ('1bb1ef672fd36fc8da58bdd1e8ab36d3412c0f595874e1631b693f512fb5e8de', (
        (72, 23, 0), (82, 22, 0), (129, 38, 0),
    )),
}
_LAYOUTS.update(kag_menus.LAYOUTS)
_POST = '0fbd527afb96a413267e25041445eeb1b074e44aa35d1d001403b5b4fd988fbf'
_TITLE = re.compile(r' \[\[[A-Za-z]{12}\]')


def _require(ok):
    if not ok:
        raise FormatError('structure', 'Unexpected KAG UI literals or command layout')


def _literal(value, accelerator=False):
    if accelerator:
        _require(type(value) is str and len(value) <= 128 and value.count('&') == 1
                 and value.partition('&')[2][:1].isalnum())
        value = value.replace('&', '')
    _require(type(value) is str and 0 < len(value) <= 128 and value.strip() == value
             and value.isprintable() and any(c.isalnum() for c in value)
             and not any(c in value for c in '"\\[]&%{}$()@;\x60'))


def _replace(original, dialect, line, left, right, value):
    if dialect == 'ui-remembrance-en-menus' and line == 20:
        # The two alternatives of the same ternary carry the same caption.
        # Neither the condition nor either shortcut belongs to the translation.
        token = '"' + original[left:right] + ' (&U)"'
        _require(original.count(token) == 2 and original.index(token) == left - 1)
        return original.replace(token, '"' + value + ' (&U)"')
    return original[:left] + value + original[right:]


def _labels(raw, encoding, dialect):
    _require(len(raw) <= 384 * 1024)
    text, _ = kag_wrap._decode(raw, encoding)
    _require('\0' not in text and dialect[3:] in _LAYOUTS)
    digest, positions = _LAYOUTS[dialect[3:]]
    lines = text.split('\n')
    units, spans = [], []
    for line, col, tail in positions:
        _require(0 < line <= len(lines))
        original = lines[line - 1]
        end = original.find('"', col) - tail
        _require(end > col)
        value = original[col:end]
        _literal(value, line in kag_menus.ACCELERATORS.get(dialect[3:], ()))
        units.append(Unit(f'{dialect[:3]}{line}', value, order=len(units)))
        spans.append((line - 1, col, end))
        lines[line - 1] = _replace(original, dialect, line, col, end, '\0')
    _require(sha256('\n'.join(lines).encode()).hexdigest() == digest)
    return Document('vn_kirikiri:kag', raw, tuple(units), tuple(spans))


def _post(raw, config):
    """One displayed wrap word touches a literal escaped title, never a command."""
    from .scenario import KagScenario

    enc = kag_wrap._settings(config)
    text, bom = kag_wrap._decode(raw, enc)
    _require(len(raw) <= 128 * 1024 and '\0' not in text)
    title = _TITLE.search(text)
    _require(title and not _TITLE.search(text, title.end()))
    original = KagScenario().parse(raw, {'variant': 'kag-text-v1', 'encoding': enc})
    _require(sum(a < title.start() and b == title.end()
                 for _, a, b, _ in original.state.spans) == 1)
    # A same-width boundary in a temporary parser view joins the preceding
    # wrap word to its own sentence. The title is immutable in the real data.
    view = text[:title.start()] + ' [r]'.ljust(len(title[0])) + text[title.end():]
    paired = kag_wrap.parse(bom + view.encode(enc), config)
    _require(len(paired.units) == 35 and paired.state.spans[0][1] == title.start()
             and paired.state.spans[1][0] == title.end())
    for a, b in reversed(paired.state.spans):
        text = text[:a] + '\0' + text[b:]
    _require(sha256(text.encode()).hexdigest() == _POST)
    state = replace(paired.state, digest=sha256(raw).hexdigest())
    return Document(paired.format_id, raw, paired.units, state)


def parse(raw, config, dialect):
    if dialect == 'io-en-postscript':
        return _post(raw, config)
    return _labels(raw, kag_wrap._settings(config), dialect)


def render(doc, edits, config, dialect):
    if dialect == 'io-en-postscript':
        return kag_wrap._render(doc, edits, config, _post)
    enc = kag_wrap._settings(config)
    checked = _labels(doc.raw, enc, dialect)
    _require(doc == checked and doc.state == checked.state)
    text, bom = kag_wrap._decode(doc.raw, enc)
    lines = text.split('\n')
    for u, (i, start, end) in zip(checked.units, checked.state, strict=True):
        if u.key in edits:
            value = edits[u.key]
            _literal(value, i + 1 in kag_menus.ACCELERATORS.get(dialect[3:], ()))
            lines[i] = _replace(lines[i], dialect, i + 1, start, end, value)
    return bom + '\n'.join(lines).encode(enc)
