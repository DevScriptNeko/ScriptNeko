# SPDX-License-Identifier: GPL-3.0-only
"""Separate literal names and line continuations in Japanese KAG layouts.

The layouts are audited on unmodified Japanese scenarios. Keys, commands,
names and line endings are pinned. Editing a quote never creates a new role.
"""
from codecs import BOM_UTF16_LE
from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError


VARIANT = 'kag-literal-roles-v1'
_LIMIT = 4 * 1024**2
# (source digest, game, CP932 layout digest, UTF-16 LE layout digest).
_LAYOUTS = (
    ('8a73ff1c9f129d37ab1f2abd97e055a265d7f9ff6fb5018bb4f3ff54de33a563', 'cicadas',
     '807718df84101e6b84d2b0fe6be47a0b059c294ee619e8d4fd63873f025e1e69',
     '030e682dd21ad281c774053079e0b673e63f8ebdfa8e864befadd673022cdec9'),
    ('d5e4e2c24cd1fd0a058948fad6e30ad53fd27771062138a32ed0fc70f3875333', 'cicadas',
     '3ea82e405883fe51fdd06884bcdb1292e6df2e3e7aa221f05d6f90ef366c0248',
     'b3d9ab11236230ad5d386db866c6ead1449fae78c59b090065ff258e2c9a8a25'),
    ('db2ff1999706ac8ddc7c1b1d982e8992b7a99e59f2a7228e4471431d9d4d5e99', 'soremata',
     '5d384035c1d22c7b71fe522eb326825e0df9aa16c7c01d302b0bc23f2b1d179b',
     '59c4208ba7b2d4539a319784a761143cbb9a16bb7a7ea58babac0ea222cae26b'),
    ('84c317c7aed201476a1bdaa0aab259c05640bda75f90d7048341718094e69607', 'collage',
     '1d04483e5d979dedc196de618fa4e8cd89c879b458f1dee59711f574aefbca08',
     'aef5da0c790e7204a3aca3992b8ad7b9e9cd43bae2d6378161b5b35a20236b83'),
    ('bf984e6412b9aa48579f2e686ebfcb9efdc1d3162d4257fbd3c9da74e7e0d789', 'collage',
     '24d83425d127920d0eb58b6e01b8aabda5cfa54ff2b7dbc5c2938b0cfe1eb686',
     'b560c24bfabcfe96236cd2a32c8f344761c4f0faeb3fefda1ad37ca43939fdc1'),
    ('2b7a1e79d9db9f52c1c4f4c004bc5e597f5a8a663174fec6fb595b6c66b8fde7', 'collage',
     'c100e9befc4d0bc5def979aab0e8903beb9672863b3ffa3c77eb01925ff1178b',
     '8f229e96ead462998dabbbde3e52b36be012c280e56eb957055ef56413ba6f0e'),
    ('4e1de28d2ecf4291e0091b70bc1b3b7520f9dea239f355b149c3f598aeaf41c7', 'collage',
     'd93f0e50eb7f9eaf27c1cf2394a801e038495f5b7673a37ced2ffb75b93bd0eb',
     '08924aa8d1940a2f1618da7911b174e77a9a84f40a83a574036de3f442395acf'),
    ('eb6c3d5b63dee927edc24b267209e8659c3f5cf007aa4b6e57af4ddb41ab064a', 'collage',
     '731578a0c09319a4cab0cd0694964c124943711d5f65414d1de05cbbb1715dc5',
     '56fb3ad952a1679f82fc59066d4a29d4233baca91b598835a8ccda1666393074'),
    ('cb17d8326b21e3b5847c8415f8b17c78679ab0398b7bc20b3e5dbdfc33af0db6', 'collage',
     '23a5430944710c49c7a4de4f3cc23e6f6de4465f41f8e693cb118c29ff2efc80',
     '267aaa6101d7394304891cb0f71f1be6d278414f461b68dd8a5d01b927d10eb3'),
    ('3221d0cedf83b60db48c560e8da4830e10381ec361a9e1c3bde2f2206705b651', 'collage',
     '93fc426a7712a070d62bc917e1bc4378e4190124c03fec5046575199c07ffd9c',
     '6f36e2c481a64f2b29b94bc165cee2cd7af9abe4aefe235c275849b3e61ec804'),
    ('3bc5b5c9aa8b7163c8484e66ca5302a23c0ada6fa4315beecc6e82878d3aea6e', 'collage',
     'f3ab4fedb9bb67cbdbd685b126a6390c567f894e5c27894e2e2b478fac116ade',
     '4d1c588e4036bfa34eaa31fd5d48b025868aeae901efdab7500cc598147b9246'),
)
SOURCE_DIGESTS = frozenset(row[0] for row in _LAYOUTS)
# Two names on separate lines are followed by audio controls. Protect
# the printed names, but never project a speaker across those controls.
_DETACHED = frozenset(('line-520-span-1', 'line-992-span-1'))
# Both positions begin with [cm] and end before a physical line break
# but contain prose in the source, even if a translation looks like a name.
_PROSE = frozenset(('line-213-span-1', 'line-248-span-1'))
# Two same-line labels in one Collage chapter omit [k]. Both match a
# repeated label in the same chapter with the full [m][k] delimiter.
_SHORT = frozenset(('line-316-span-0', 'line-1587-span-0'))
_PS = re.compile(r'\[ps (?:s=[^\s\[\]]+ +n|storage=[^\s\[\]]+ +name)=([\u3400-\u9fff]{1,32}) *\]')


@dataclass(frozen=True)
class _Snapshot:
    digest: str
    encoding: str
    layout: str


def config(encoding='cp932'):
    if type(encoding) is not str or encoding not in ('cp932', 'utf-16-le'):
        raise FormatError('config', 'Choose CP932 or UTF-16 LE with BOM for literal KAG names')
    return {'variant': VARIANT, 'encoding': encoding}


def _capture(settings):
    if not isinstance(settings, Mapping):
        raise FormatError('config', 'Expected KAG literal name settings')
    captured = {}
    for key in settings:
        if type(key) is not str or key not in ('variant', 'encoding') or key in captured:
            raise FormatError('config', 'Unknown or duplicate KAG setting')
        value = settings[key]
        if type(value) is not str:
            raise FormatError('config', 'Expected string KAG settings')
        captured[key] = value
    if captured != config(captured.get('encoding')):
        raise FormatError('config', 'Missing or invalid KAG literal name settings')
    return captured['encoding']


def validate_config(settings):
    _capture(settings)


def _classify(base, game):
    """Use only the original positions. Never carry a preceding speaker."""
    text, spans = base.state.text, base.state.spans
    hidden, speakers = set(), {}
    if game == 'cicadas':
        names = {}
        for number, line in enumerate(text.splitlines(), 1):
            name = _PS.match(line)
            if name and line.endswith('[pe]') and line.count('[ps') == line.count('[pe]') == 1:
                names[number] = name[1]
        for unit in base.units:
            number = int(unit.key.split('-')[1])
            if number in names:
                speakers[unit.key] = names[number]
        return hidden, speakers
    for i, unit in enumerate(base.units):
        key, start, end, _ = spans[i]
        if game == 'soremata' and unit.source == '\\' and text.startswith('\r\n', end):
            hidden.add(key)
            continue
        if not (1 <= len(unit.source) <= 16 and unit.source.isalnum() and i + 1 < len(spans)):
            continue
        following, after = spans[i + 1][:2]
        gap = text[end:after]
        if game == 'soremata':
            # [cm]Name CRLF, or a single explicit [er] line continuation.
            cm = start >= 4 and text[start - 4:start] == '[cm]' and (
                start == 4 or text[start - 5] == '\n')
            er = key == 'line-148-span-0' and start >= 7 and text[start - 7:start] == '[er]\\\r\n'
            if not (cm or er) or len(unit.source) not in (2, 3) or key in _PROSE:
                continue
            if key in _DETACHED and cm:
                hidden.add(key)
                continue
            if gap != '\r\n':
                continue
        else:
            if start and text[start - 1] != '\n':
                continue
            if gap != '[m][k]' and not (key in _SHORT and gap == '[m]'):
                continue
        hidden.add(key)
        speakers[following] = unit.source
    return hidden, speakers


def _fingerprint(base, hidden):
    """Hash verbatim bytes outside editable spans with length framing."""
    state = base.state
    h = sha256()
    previous = 0
    byte_position = len(state.bom)
    for key, start, end, _ in state.spans:
        if key in hidden:
            continue
        gap = len(state.text[previous:start].encode(state.encoding))
        length = len(state.text[start:end].encode(state.encoding))
        h.update(gap.to_bytes(4, 'little'))
        h.update(base.raw[byte_position:byte_position + gap])
        h.update(key.encode('ascii') + b'\0')
        previous = end
        byte_position += gap + length
    h.update(base.raw[byte_position:])
    return h.hexdigest()


def _parse(raw, encoding):
    from .scenario import KagScenario

    if type(raw) is not bytes or len(raw) > _LIMIT:
        raise FormatError('limit', 'Expected a bounded KAG scenario')
    utf16 = encoding == 'utf-16-le'
    if raw.startswith(BOM_UTF16_LE) != utf16:
        raise FormatError('encoding', 'UTF-16 LE requires its BOM')
    base = KagScenario().parse(raw, {'variant': 'kag-text-v1', 'encoding': encoding})
    game = 'collage' if '[m][k]' in base.state.text else 'soremata'
    if '[ps ' in base.state.text:
        game = 'cicadas'
    hidden, speakers = _classify(base, game)
    layout = _fingerprint(base, hidden)
    verified = any(g == game and (wide if utf16 else narrow) == layout
                   for _, g, narrow, wide in _LAYOUTS)
    if not verified and game == 'cicadas':
        from .kag_attributes import recognizes
        verified = recognizes(base)
    if not speakers or not verified:
        raise FormatError('structure', 'Unrecognized KAG literal name layout')
    units = []
    for unit in base.units:
        if unit.key not in hidden:
            units.append(replace(unit, order=len(units), speaker=speakers.get(unit.key)))
    state = _Snapshot(base.state.digest, encoding, layout)
    return base, Document(base.format_id, raw, tuple(units), state)


def candidate(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= _LIMIT:
        return False
    if sha256(raw).hexdigest() in SOURCE_DIGESTS:
        return True
    encoding = 'utf-16-le' if raw.startswith(BOM_UTF16_LE) else 'cp932'
    if not any(anchor.encode(encoding) in raw for anchor in ('[m][k]', '[cm]', '[ps ')):
        return False
    try:
        _parse(raw, encoding)
    except FormatError:
        return False
    return True


def parse(raw, config):
    return _parse(raw, _capture(config))[1]


def _matches(doc, checked):
    return (type(doc.raw) is bytes and type(doc.api_version) is int and doc == checked
            and type(doc.state) is _Snapshot and doc.state == checked.state)


def render(doc, translations, config):
    from .scenario import KagScenario

    if type(doc) is not Document or not isinstance(translations, Mapping):
        raise FormatError('snapshot', 'Expected the inspected KAG literal name document')
    raw = doc.raw
    encoding = _capture(config)
    base, checked = _parse(raw, encoding)
    if not _matches(doc, checked):
        raise FormatError('snapshot', 'KAG text or labels changed after import')
    values = KagScenario._capture_targets(translations, {u.key: u.source for u in checked.units})
    if not _matches(doc, checked):
        raise FormatError('snapshot', 'KAG snapshot changed while reading translations')
    if sum(map(len, values.values())) > _LIMIT:
        raise FormatError('limit', 'KAG translation exceeds the text budget')
    if any(not value or value.endswith('\\') for value in values.values()):
        raise FormatError('structure', 'A translation cannot remove text or add a line continuation')
    output = KagScenario().render(base, values, {'variant': 'kag-text-v1', 'encoding': encoding})
    if output != raw:
        _, fresh = _parse(output, encoding)
        expected = tuple(replace(u, source=values.get(u.key, u.source)) for u in checked.units)
        if fresh.units != expected:
            raise FormatError('structure', 'Translation changed KAG text positions or labels')
    return output
