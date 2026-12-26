# SPDX-License-Identifier: GPL-3.0-only
"""Verified Midsummer Haze quote continuations and MainWindow prompts."""
from dataclasses import replace
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit
from . import kag_ioce, kag_wrap


# Pinned rows: speaker label, closing quote, exact number of visible spans.
# Each original range contains a single complete quotation. The wait, speed,
# sound and scene commands in those ranges do not branch or change speaker.
# Do not learn roles from translated punctuation, unmatched quotation marks,
# parentheticals, combined names or the custom English spacing macro.
_QUOTES = {
    'haze-en-quoted': (
        (308, 311, 2), (600, 603, 2), (755, 759, 2), (786, 789, 2), (864, 867, 2),
        (917, 920, 2), (963, 975, 6), (984, 987, 2), (1073, 1083, 2), (1113, 1116, 2),
        (1223, 1226, 2), (1244, 1246, 1), (1385, 1388, 2), (1398, 1401, 2), (1462, 1465, 2),
        (1473, 1476, 2), (1569, 1572, 2), (1597, 1600, 2), (1608, 1611, 2), (1625, 1628, 2),
        (1639, 1642, 2), (1672, 1678, 3), (1693, 1704, 3), (1732, 1735, 2), (1820, 1823, 2),
        (2127, 2130, 2), (2142, 2146, 2), (2164, 2169, 3),
    ),
    'haze-ja-quoted': (
        (307, 310, 2), (599, 602, 2), (736, 744, 5), (754, 759, 3), (786, 789, 2),
        (864, 867, 2), (917, 920, 2), (963, 975, 6), (984, 987, 2), (1073, 1083, 2),
        (1113, 1116, 2), (1223, 1226, 2), (1244, 1246, 1), (1386, 1389, 2), (1399, 1402, 2),
        (1463, 1466, 2), (1474, 1477, 2), (1511, 1512, 2), (1570, 1573, 2), (1598, 1601, 2),
        (1609, 1612, 2), (1626, 1629, 2), (1640, 1643, 2), (1660, 1663, 2), (1673, 1680, 4),
        (1695, 1706, 3), (1729, 1730, 2), (1734, 1737, 2), (1756, 1757, 3), (1759, 1760, 3),
        (1762, 1763, 2), (1765, 1766, 2), (1813, 1814, 2), (1819, 1820, 3), (1822, 1825, 2),
        (1958, 1959, 2), (2129, 2132, 2), (2144, 2148, 2), (2160, 2161, 3), (2166, 2171, 3),
    ),
}
_MARKS = {
    'haze-en-quoted': '356314c189634db554afbd32d18144d5833e397fd11085917233ccbd536a4087',
    'haze-ja-quoted': '31adb700dcd2a9393f37ea0d08a75a428de12b4ca36e988e1fa84cb31a2f84f9',
}


def _require(ok):
    if not ok:
        raise FormatError('structure', 'Unexpected Midsummer Haze label, text or command layout')


def quoted(doc, cfg, dialect):
    text, _ = kag_wrap._decode(doc.raw, cfg['encoding'])
    english = dialect == 'haze-en-quoted'
    if english:
        spans = doc.state.spans
    else:
        from . import kag_labels

        base, _ = kag_labels._parse(doc.raw, cfg['encoding'])
        keys = {u.key for u in doc.units}
        spans = [(a, b) for key, a, b, _ in base.state.spans if key in keys]
    pieces, at, by_row = [], 0, {}
    for i, (unit, (left, right)) in enumerate(zip(doc.units, spans, strict=True)):
        pieces.extend((text[at:left], '\0'))
        at = right
        by_row.setdefault(int(unit.key.split('-')[1]), []).append(i)
    layout = ''.join(pieces) + text[at:]
    _require(sha256(layout.encode()).hexdigest() == _MARKS[dialect])
    lines = layout.split('\n')
    units = list(doc.units)
    for start, end, size in _QUOTES[dialect]:
        label = lines[start - 1].removesuffix('\r')
        match = (kag_wrap._HAZE_NAME.fullmatch(label) if english
                 else re.fullmatch(r'【(\w{1,32})】\[r\]', label))
        _require(match and match[1].isalnum())
        indices = [i for row in range(start + 1, end + 1) for i in by_row.get(row, ())]
        _require(len(indices) == size and indices[-1] - indices[0] == size - 1)
        for i in indices:
            _require(units[i].speaker in (None, match[1]))
            units[i] = replace(units[i], speaker=match[1])
    return tuple(units)


# Row, then (relative row, quoted slot, fixed head and tail, split width).
# Split adjacent TJS string literals deterministically, leaving concatenation,
# dynamic page names, spaces, punctuation and exception text untouched.
_FULL = ((0, 0, 0, 0, None),)
_PARENS = ((0, 0, 1, 1, None),)
_END = ((0, 0, 0, 1, None),)
_SAVE = ((0, 0, 0, 0, 25), (1, 0, 0, 0, None))
_BASE = ((472, _FULL), (1493, _PARENS), (1520, _PARENS), (1556, _PARENS))
_SLOTS = {
    'ui-haze-en-prompts': _BASE + (
        (1809, _END), (1811, ((0, 0, 0, 2, None),)), (1811, ((0, 1, 2, 0, None),)),
        (1813, ((0, 0, 2, 2, None),)), (1826, _END),
    ),
    'ui-haze-ja-prompts': _BASE + (
        (1675, _SAVE), (1703, _SAVE), (1767, _FULL), (1767, ((0, 1, 0, 0, None),)),
        (1787, ((0, 0, 0, 0, 12), (1, 0, 0, 0, 20), (2, 0, 0, 1, None))),
        (1789, ((0, 2, 0, 0, None),)),
        (1809, _END), (1813, _END), (1813, ((0, 1, 1, 1, None),)),
        (1825, _END), (1827, ((0, 1, 1, 1, None),)),
    ),
}
_SHAPE = {
    'ui-haze-en-prompts': 'de9ac75d5ed85bf0787bf0ba39011931aea2f771b52b52d108fad6c7be575805',
    'ui-haze-ja-prompts': '44cb48fcb794a7c5078b750e35e2b5115497d418e29edded0f0f6768e5c1838c',
}
_LITERAL = re.compile(r'"([^"\\\r\n]*)"')


def _chunks(value, slots):
    if slots == _SAVE:
        # The two original complete alerts include parenthesized details.
        _require(type(value) is str and len(value) <= 128 and value.strip() == value)
        kag_ioce._literal(value.replace('(', '').replace(')', ''))
    else:
        kag_ioce._literal(value)
    chunks = []
    for *_, width in slots:
        chunks.append(value[:width])
        value = value[width:]
    return tuple(chunks)


def parse(raw, cfg, dialect):
    _require(len(raw) <= 384 * 1024)
    text, _ = kag_wrap._decode(raw, kag_wrap._settings(cfg))
    _require('\0' not in text)
    lines = text.split('\n')
    units, layout = [], []
    for row, slots in _SLOTS[dialect]:
        parts, spans = [], []
        for offset, ordinal, head, tail, _ in slots:
            number = row - 1 + offset
            _require(number < len(lines))
            quotes = tuple(_LITERAL.finditer(lines[number]))
            _require(ordinal < len(quotes))
            start, end = quotes[ordinal].span(1)
            start += head
            end -= tail
            _require(start <= end)
            parts.append(lines[number][start:end])
            spans.append((number, start, end))
        value = ''.join(parts)
        _require(tuple(parts) == _chunks(value, slots))
        suffix = f'-{slots[0][1]}' if slots[0][1] else ''
        units.append(Unit(f'ui-{row}{suffix}', value, order=len(units)))
        layout.append(tuple(spans))
    for spans in reversed(layout):
        for number, start, end in reversed(spans):
            line = lines[number]
            lines[number] = line[:start] + '\0' + line[end:]
    _require(sha256('\n'.join(lines).encode()).hexdigest() == _SHAPE[dialect])
    return Document('vn_kirikiri:kag', raw, tuple(units), tuple(layout))


def render(document, edits, cfg, dialect):
    before = parse(document.raw, cfg, dialect)
    _require(document == before and document.state == before.state)
    encoding = kag_wrap._settings(cfg)
    text, bom = kag_wrap._decode(before.raw, encoding)
    lines = text.split('\n')
    for unit, spans, (_, slots) in reversed(tuple(zip(before.units, before.state, _SLOTS[dialect], strict=True))):
        if unit.key in edits:
            parts = _chunks(edits[unit.key], slots)
            for (number, start, end), part in zip(spans, parts, strict=True):
                line = lines[number]
                lines[number] = line[:start] + part + line[end:]
    return bom + '\n'.join(lines).encode(encoding)


# Original English spans that do not use the normal one-word-per-wrap
# convention. Store lengths and digests only. Never apply the source
# layout to a translation or infer a break from the number of characters.
_ORIGINAL_WORDS = {
    'wrap-237-28': ('cb94e4f4712aec16a1e19d4d883ea7aa26d2ec86d1b056f5dee5c0802f9e7a5d',
                    (6, 16)),
    'wrap-347-44': ('3c1f17ae382476a75288aca51ed88c81bc92edda34106f3dfd7716d9de599450',
                    (5, 3)),
    'wrap-375-55': ('1acaf4408962a5ca3968d0a98abe6165c9ca07118f965b832431a3b192291ac5',
                    (7, 5, 4, 8)),
    'wrap-380-58': ('0d557cab306c3549b63c0d25fdaee33cfd4398f5c467335b0c738361381d811f',
                    (4, 4, 5, 4, 10)),
    'wrap-411-62': ('0ee214227eb098fe75f4d7e6e1d25268b01e154cae80663c9bb680a3e051c17d',
                    (4, 6, 6, 4, 5, 4, 8, 4, 2, 5, 7, 6)),
    'wrap-480-71': ('59723a93d30f7ec5d59cb543ea45013a68ee7cc4b04552ad5b972a31b0cf485b',
                    (8, 5, 3, 9, 3, 8)),
    'wrap-710-129': ('252a1d77e73b24c3c59474b1120c4f3291f57eb12143756b56d4714facdb7f24',
                    (8, 5, 4, 2, 3, 5, 5, 4, 5)),
    'wrap-721-132': ('e0b359deeeddc60fe6c20d16ee65030107e9c083b74bc46444c6c62e6d510a52',
                    (4, 5, 6, 2, 8, 4, 3, 1, 6, 6, 9, 1, 4, 5, 4, 1, 6, 9, 6, 8)),
    'wrap-733-136': ('7b34c3d94ac7ade8b38afcb19db8aebfc6a56b76b4612e643632e5201e860d94',
                    (5, 7, 5, 3, 5, 2, 3, 6, 2, 3, 5, 2, 2, 3, 4, 3, 6)),
    'wrap-738-139': ('8831b93c7e717fb0305965a2cfaa44fd8014006714e41b67bc482fe49556c747',
                    (6, 3, 3, 3, 5, 4, 3, 4, 5, 4, 7, 3, 8)),
    'wrap-764-148': ('611225bc4dc2e0d74f71e9d104cd0eee171de3e38a4076e49d332ec72a74c142',
                    (5, 5, 3, 4, 4, 3, 7)),
    'wrap-799-157': ('37123e7da49e27965a93912f9e942d4cd222728a490c56e742649326477351b1',
                    (8, 4, 6)),
    'wrap-865-166': ('409e455d774c30a0043b1092bd337546569669d8ff8f5ffe2bfd6206718aa4e9',
                    (5, 5)),
    'wrap-885-173': ('4c9cf59fb69b49b0d7985c6ffe5fb2b0b4940b0bee4ace3fcb726880adfbe2fd',
                    (8, 8)),
    'wrap-912-181': ('4610572d51977f9603eb9c34ff66f54ff1e56f70a53dbd3d3e8e386d1581e01a',
                    (6, 4, 4, 5, 4, 4, 2, 7)),
    'wrap-918-185': ('2bd7263bb1ea4f8767bbcc5bbae77b73a1b2995f2d9c300b8992676f3699949e',
                    (6, 4)),
    'wrap-920-186': ('e7e7649c0b4a4888e9abc956da982ed739050a140c92de719433e23eb52848a9',
                    (7, 8)),
    'wrap-932-188': ('b6971e46c5e8bb1ad31b224f264d50534953ed606e27e6bab1788e6ec2b39460',
                    (4, 7, 6, 13)),
    'wrap-937-191': ('f304a3207b9763cbf57acc24c9fa8cf61b741e29c01c4dc8be0ca3dbdd79e062',
                    (5, 5, 4, 5, 7, 6)),
    'wrap-957-194': ('cf09a6849fb8dc55c077d11a35ed8fe74396229f4c84fdb4788758bca08ba9b6',
                    (8, 5, 5, 6, 4, 7, 4, 4, 1, 5, 5)),
    'wrap-978-204': ('be922d6c1add2f6fee25a8c36054515e3306dff6e4ffb476325945865f84cf1e',
                    (3, 5, 2, 8, 4, 3, 1, 6, 8, 4, 1, 9, 6, 8)),
    'wrap-1128-237': ('44c25297149624e987a1fba3b018afad15e7dc9c22ff070487a0545b9c9ae92a',
                    (4, 6, 7, 7, 9, 6, 4, 4, 2, 2, 3, 6, 8)),
    'wrap-1130-238': ('b72b1127a83f778d538285d313d928cf7d7099e4aaa0cab29584d68c159004bd',
                    (7, 6, 3, 1, 7, 9, 3, 6, 2, 3, 10, 3, 10, 8, 2, 6, 4)),
    'wrap-1136-242': ('4c9cf59fb69b49b0d7985c6ffe5fb2b0b4940b0bee4ace3fcb726880adfbe2fd',
                    (8, 8)),
    'wrap-1265-282': ('e8080236c038913e138a62d5b436f0295d659d73cb32e8b81bacc2dbc1a351ec',
                    (6, 4, 6, 6, 4, 7, 2, 4, 6, 1, 5, 4, 8, 4, 4, 6)),
    'wrap-1298-288': ('73bacb8482545b99d08012204d58ea3b2b24bbf38a89fa7e38e0dbffc4b2f41f',
                    (4, 3, 6)),
    'wrap-1338-296': ('2dadf4dafc342a37055dfaa4e6badc0889241e99701e36fc1aa36cbc521ba286',
                    (5, 4, 4, 1, 6, 4, 4, 4, 4, 6)),
    'wrap-1386-300': ('2bd7263bb1ea4f8767bbcc5bbae77b73a1b2995f2d9c300b8992676f3699949e',
                    (6, 4)),
    'wrap-1399-303': ('2bd7263bb1ea4f8767bbcc5bbae77b73a1b2995f2d9c300b8992676f3699949e',
                    (6, 4)),
    'wrap-1447-312': ('13b160e492fc5f38e877d69b14844eb7482fa7195734be224cf5d9afb6a3014f',
                    (8, 5, 6, 3, 5, 4, 2, 5, 3, 4, 6)),
    'wrap-1463-318': ('2bd7263bb1ea4f8767bbcc5bbae77b73a1b2995f2d9c300b8992676f3699949e',
                    (6, 4)),
    'wrap-1465-319': ('931e9e6cb914427bec2f268548927087423920acafebbbd7c9911a26b91083d6',
                    (7, 6)),
    'wrap-1474-321': ('2bd7263bb1ea4f8767bbcc5bbae77b73a1b2995f2d9c300b8992676f3699949e',
                    (6, 4)),
    'wrap-1476-322': ('c23cf5a826b757e803f37a559692bfdff9e27cc82a4e2d5803332602d3acee33',
                    (4, 6)),
    'wrap-1508-330': ('dc488952cfc5dd418bac3ddf69c2c5c46b3e561edc0318d634ee32f6c052513a',
                    (6, 5, 5, 4, 4, 8, 3, 5, 4, 5, 5)),
    'wrap-1660-381': ('8ccd713f7b62259b28b97b09d313db09bc42a27f88a056eb8adc02af545253c9',
                    (3, 3, 3, 6, 2, 4)),
    'wrap-1800-428': ('cd043ee598423ec6f7401897210f51fa39a1f017d736ef951a534c5de1913546',
                    (6, 4, 4, 1, 6, 4, 3, 3, 2, 4, 1, 5, 7, 4, 2, 3, 4, 5, 3, 4, 12, 4, 5, 4, 5, 3, 2, 4, 3, 4, 7)),
    'wrap-1932-467': ('7cecd79e2f87a3e1d1914f0b805117833812d130377b803b187713ecce3188b6',
                    (5, 8)),
    'wrap-2013-489': ('e8acfdf20850e9e6cd80fe62bdc4c62636c4d4b0fc60105b1f3568d5a64ba915',
                    (3, 11)),
    'wrap-2119-514': ('bb933b1def89802a57410d7fbe9751ecb8955e3dc23ba1c5cb8eea04b48620d4',
                    (2, 4, 4, 7, 1, 6, 2, 3, 5, 3, 2, 11)),
    'wrap-2128-516': ('b19a53bb5c02a65c231c43c5df57bc69bf0dc3a57dff9cc070557cb3b6cf7a43',
                    (7, 3, 3, 3, 5, 3, 4, 4, 3, 7, 2, 2, 2, 5)),
    'wrap-2159-524': ('36ec27538012ec85a55dd614d6b2d83f8e085039007c31bbcd255022372ad776',
                    (3, 5, 4, 3, 2, 4, 2, 3, 5, 4)),
    'wrap-2260-552': ('b1c5335815a8408d52c7f27a362cd5169e5145100ae06a1c00250a2c0af8c57d',
                    (1, 5, 5, 6, 3, 4, 2, 3, 5, 3, 5, 4)),
}


def restore_wraps(raw, edits, cfg):
    # The normal writer has already validated and encoded every edit.
    # Re-parse to locate the spans after translation and Unicode promotion.
    recover = {}
    for key, value in edits.items():
        pin = _ORIGINAL_WORDS.get(key)
        if pin and sha256(value.encode()).hexdigest() == pin[0]:
            recover[key] = pin[1]
    if not recover:
        return raw
    doc = kag_wrap.parse(raw, cfg)
    text, bom = kag_wrap._decode(raw, cfg['encoding'])
    pieces, at = [], 0
    for u, (start, end) in zip(doc.units, doc.state.spans, strict=True):
        if u.key not in recover:
            continue
        widths = recover.pop(u.key)
        _require(u.source == edits[u.key])
        pos = 0
        pieces.append(text[at:start])
        for width in widths:
            word = u.source[pos:pos + width]
            _require(len(word) == width)
            pieces.append('[wrap text="' + word.replace('"', '-') + '"]' + word)
            pos += width
            if u.source[pos:pos + 1] == ' ':
                pieces.append(' ')
                pos += 1
        _require(pos == len(u.source))
        at = end
    _require(not recover)
    pieces.append(text[at:])
    return bom + ''.join(pieces).encode(cfg['encoding'])
