# SPDX-License-Identifier: GPL-3.0-only
"""Literal paired KAG text and wrap attributes in reviewed insani patches."""
from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit


VARIANT = 'insani-wrap-v1'
_FORMAT = 'vn_kirikiri:kag'
_MAX_BYTES = 4 * 1024**2
_MAX_WORDS = 50000
_MAX_RUN = 4096
_MAX_LINES = 100000
_BOM = b'\xff\xfe'
_BACKSLASH = '[wrap text="\\"]\\'
# Each nonempty attribute must be mirrored in an actual KAG display span.
_PAIR = re.compile(r'\[wrap text="([^"\\\[\]\r\n]{0,512}|\\)"\]([^\[\r\n]{1,1024})(?=\[|$)')
_CONTROL = re.compile(r'\[\s*(wrap|name|dia)\b', re.IGNORECASE | re.ASCII)
_NAME = re.compile(
    r'^\[name\]\[wrap text="([A-Za-z .\x27-]{1,30})"\]\1\[r\]'
    r'\[wrap text="([A-Za-z .\x27-]{1,30})"\]\2\[dia\](?:\[k\])?')
_FONT = re.compile(r'\[font color=0x[0-9A-Fa-f]{6}\] ?')
_BAD = re.compile(r'[\x00-\x1f\x7f-\x9f\u2028\u2029\ufeff\[\]\\@&{}]')
_ACTIVE = re.compile(r'(?:^| )%')
# Hash the reviewed command layout with one marker per editable run.
# Replacing the displayed text, punctuation or encoding preserves this hash.
_HAZE = 'e17c1e12a57c2c76c00491d159c42d11d29574a5a6d76af087da65dbda1ed4b5'
_HAZE_LABELS = '3cdbdae58f168781d90845dedaa7838c883b71bf83be83ac2710f4288f2ee6ab'
_HAZE_NONLABELS = frozenset((551, 738, 1898, 2212, 2215, 2218, 2685, 2686, 2687,
                             2688, 2689, 2690, 2692, 2708, 2709, 2710))
_CICADAS = frozenset((
    '8a9fe70edcc724badb245dd807efc53185d2252a7172e6959cbc936a0aab58a3',
    'b54a866e922d337980d0d756db7eaf25e3b712a19712dda1b14ee765083daff5',
))
_PS = re.compile(r'\[ps (?:s=[^\s\[\]]+ +n|storage=[^\s\[\]]+ +name)=([A-Za-z]{1,32}) *\]')
_HAZE_NAME = re.compile(r'\[wrap text="([A-Za-z]{1,32}|\?{3})"\]\1\[r\]')
_SOREMATA = 'a2e9c47623f494646fef14a345c56e7e8c16b8d1172a91ee3d4e46bccc43b6bb'
_SOREMATA_NAMES = '7f1b5d667771f2df4a2c79116e510489dc767cb80e1f21c0059270e5e4b61268'
_CM_NAME = re.compile(r'\[cm\]\[wrap text="([A-Za-z]{1,32})"\]\1 ')


def config(encoding='cp932'):
    if type(encoding) is not str or encoding not in ('cp932', 'utf-16-le'):
        raise FormatError('config', 'Choose CP932 or UTF-16LE with BOM')
    return {'variant': VARIANT, 'encoding': encoding}


def _settings(settings):
    if not isinstance(settings, Mapping):
        raise FormatError('config', 'Expected KAG wrap settings')
    captured = {}
    for key in settings:
        if type(key) is not str or key not in ('variant', 'encoding') or key in captured:
            raise FormatError('config', 'Unexpected KAG wrap setting')
        captured[key] = settings[key]
    if type(captured.get('variant')) is not str or captured['variant'] != VARIANT:
        raise FormatError('config', 'Unexpected KAG wrap variant')
    return config(captured.get('encoding'))['encoding']


def validate_config(settings):
    _settings(settings)


def _require(ok):
    if not ok:
        raise FormatError('syntax', 'Expected literal paired KAG wrap text')


def _decode(raw, encoding):
    if type(raw) is not bytes or len(raw) > _MAX_BYTES:
        raise FormatError('limit', 'KAG wrap document exceeds its byte budget')
    bom = _BOM if encoding == 'utf-16-le' else b''
    try:
        if not raw.startswith(bom) or raw.startswith((b'\xef\xbb\xbf', b'\xfe\xff')):
            raise ValueError()
        text = raw[len(bom):].decode(encoding)
        if ('\ufeff' in text or text.count('\n') + text.count('\r') > _MAX_LINES * 2
                or bom + text.encode(encoding) != raw):
            raise ValueError()
    except (UnicodeError, ValueError) as error:
        raise FormatError('encoding', 'Expected exact CP932 or BOM-prefixed UTF-16LE') from error
    return text, bom


def _safe(text):
    return (0 < len(text) <= _MAX_RUN and text.strip() == text
            and not _BAD.search(text) and not _ACTIVE.search(text))


def _speaker(line, controls):
    if not controls['name'] and not controls['dia']:
        return None, 0
    prefix = _NAME.match(line)
    _require(prefix and controls['name'] == controls['dia'] == 1 and line.endswith('[r][me]'))
    # Only paired literal names and their same-line display region. No state
    # crosses a message end, command, speaker change or physical newline.
    at, end = prefix.end(), len(line) - len('[r][me]')
    _require(at < end and line.startswith('[wrap ', at))
    while at < end:
        token = _PAIR.match(line, at) or _FONT.match(line, at)
        _require(token and token.end() <= end)
        at = token.end()
    _require(at == end and all(name == name.strip() for name in prefix.groups()))
    return ' '.join(prefix.groups()), prefix.end()


@dataclass(frozen=True)
class _State:
    digest: str
    encoding: str
    spans: tuple
    indents: tuple


def _literal_speakers(text, units, spans, indents):
    if '\0' in text or not any(tag in text for tag in ('[ps ', 'layerkesu', '[cm][wrap ')):
        return units, spans, indents
    parts = []
    previous = 0
    for left, right in spans:
        parts.extend((text[previous:left], '\0'))
        previous = right
    layout = ''.join(parts) + text[previous:]
    fingerprint = sha256(layout.encode()).hexdigest()
    if fingerprint not in (_HAZE, _SOREMATA) and fingerprint not in _CICADAS:
        return units, spans, indents
    lines = layout.splitlines()
    names = {}
    locked = set()
    if fingerprint == _HAZE:
        originals = text.splitlines()
        labels = []
        for number, line in enumerate(lines, 1):
            if line != '\0[r]' or number in _HAZE_NONLABELS:
                continue
            match = _HAZE_NAME.fullmatch(originals[number - 1])
            _require(match)
            labels.append(match[0])
            locked.add(number)
            # A parenthetical and three intervening commands separate these
            # names from dialogue. Never infer identity from edited quotes.
            if number not in (695, 755, 963, 1244) and match[1] != '???':
                names[number + 1] = match[1]
        _require(sha256('\n'.join(labels).encode()).hexdigest() == _HAZE_LABELS)
    elif fingerprint == _SOREMATA:
        originals = text.splitlines()
        labels = []
        for number, line in enumerate(lines, 1):
            # Two identical positions hold ordinary prose in this release.
            if line != '[cm]\0 ' or number in (231, 266):
                continue
            match = _CM_NAME.fullmatch(originals[number - 1])
            _require(match)
            labels.append(match[0])
            locked.add(number)
            # The next two names are separated by sound commands.
            if number not in (538, 1010):
                names[number + 1] = match[1]
        _require(sha256('\n'.join(labels).encode()).hexdigest() == _SOREMATA_NAMES)
    else:
        for number, line in enumerate(lines, 1):
            match = _PS.match(line)
            if match and line.endswith('[pe]') and line.count('[ps') == line.count('[pe]') == 1:
                names[number] = match[1]
    bound, kept, margins = [], [], []
    for unit, span, indent in zip(units, spans, indents, strict=True):
        number = int(unit.key.split('-')[1])
        if number in locked:
            continue
        bound.append(replace(unit, order=len(bound), speaker=names.get(number, unit.speaker)))
        kept.append(span)
        margins.append(indent)
    return bound, kept, margins


def _parse(raw, encoding):
    # Reuse the stock scanner to exclude code, labels, comments and macros.
    # Mask only the exact opaque escape pair, preserving character positions.
    from .scenario import KagScenario

    text, bom = _decode(raw, encoding)
    if '[wrap text="' not in text:
        raise FormatError('empty', 'No paired KAG wrap text')
    masked = text.replace(_BACKSLASH, _BACKSLASH.replace('\\', '!'))
    stock = KagScenario().parse(bom + masked.encode(encoding),
                                {'variant': 'kag-text-v1', 'encoding': encoding})
    visible = {start: end for _, start, end, _ in stock.state.spans}
    units, spans, indents = [], [], []
    offset = count = 0
    for number, physical in enumerate(text.splitlines(keepends=True), 1):
        if number > _MAX_LINES:
            raise FormatError('limit', 'KAG wrap line budget exceeded')
        line = physical.rstrip('\r\n')
        controls = {'name': 0, 'dia': 0, 'wrap': 0}
        for token in _CONTROL.finditer(line):
            controls[token[1].lower()] += 1
        speaker, prefix = _speaker(line, controls)
        seen = 0
        start = stop = 0
        indent = False
        pieces = []

        def finish():
            if not pieces:
                return
            value = ''.join(pieces)
            _require(_safe(value))
            key = f'wrap-{number}-{len(units)}'
            spans.append((offset + start, offset + stop))
            indents.append(indent)
            units.append(Unit(key=key, source=value, order=len(units), speaker=speaker))
            pieces.clear()

        for pair in _PAIR.finditer(line):
            seen += 1
            count += 1
            if count > _MAX_WORDS:
                raise FormatError('limit', 'KAG wrap token budget exceeded')
            attr, display = pair.groups()
            word = display.rstrip(' \t')
            _require(attr == word.replace('"', '-') and not word.startswith((' ', '\t')))
            if not word:
                continue
            end = pair.start(2) + len(word)
            actual = visible.get(offset + pair.start(2))
            if (actual is not None and actual > offset + pair.end()
                    and line.startswith('[[', pair.end())):
                # The literal escaped bracket belongs to the same KAG span.
                # Never edit just a prefix of that ambiguous display unit.
                continue
            _require(actual == offset + end)
            if pair.start() < prefix or word == '\\' or not word.strip():
                continue
            # True Remembrance repeats its leading ideographic space in
            # both copies of the first word. Keep it as layout, outside the
            # editable value, only after confirming the literal pair above.
            leading = encoding == 'utf-16-le' and word.startswith('\u3000')
            if leading:
                word = word[1:]
            _require(_safe(word))
            gap = line[stop:pair.start()]
            if pieces and (leading or gap.strip(' ')):
                finish()
            if not pieces:
                start = pair.start()
                indent = leading
            else:
                pieces.append(gap)
            pieces.append(word)
            stop = end
        finish()
        _require(seen == controls['wrap'])
        offset += len(physical)
    units, spans, indents = _literal_speakers(text, units, spans, indents)
    if not units:
        raise FormatError('empty', 'No editable paired KAG wrap text')
    state = _State(sha256(raw).hexdigest(), encoding, tuple(spans), tuple(indents))
    return Document(_FORMAT, raw, tuple(units), state)


def parse(raw, config):
    return _parse(raw, _settings(config))


def candidate(name, raw):
    if type(name) is not str or not name.casefold().endswith('.ks') or type(raw) is not bytes:
        return False
    try:
        return bool(_parse(raw, 'utf-16-le' if raw.startswith(_BOM) else 'cp932').units)
    except FormatError:
        return False


def _matches(doc, checked):
    return (type(doc.raw) is bytes and doc.raw == checked.raw and doc.format_id == _FORMAT
            and type(doc.api_version) is int and doc.api_version == 1 and not doc.diagnostics
            and doc.units == checked.units and type(doc.state) is _State and doc.state == checked.state)


def _wrap(value, indent=False):
    if not _safe(value):
        raise FormatError('text', 'Expected plain single-line KAG wrap text without controls')
    words = re.findall(r'[^ ]+| +', value)
    if indent:
        words[0] = '\u3000' + words[0]
    if any(len(part) > 512 for part in words):
        raise FormatError('limit', 'KAG wrap word exceeds its size budget')
    return ''.join(part if part.startswith(' ') else
                   '[wrap text="' + part.replace('"', '-') + '"]' + part for part in words)


# True Remembrance, reviewed English archive. The first digest pins the
# noneditable command layout. The second pins every authored name block,
# including its wrap syntax, in order. Other wrap dialects remain unchanged.
_REMEMBRANCE = {
    '2a36697e5609375852585a94827d127b9e3dd6229fff2fa8cb6668394a5c42be':
        'cb45fd4b6ffea58d8e160205dbbcf23e3ccc52cea7abc6f6fe5ab33412a1f7b5',
    'e99353519f7629c161f11550cce0411179bf353778cd945f7305b8795b1db1c3':
        '01eefca4edd5c95813f8060c240dc744fd3f9c139637c810af029f1ebfea7dbf',
    '4cc854c38bf727763ef08f9cd6c908def79f7f00d485d4646d63f044523454c9':
        'be7e73db879b50fecd8ba762e090df3428a33e5949f88c4ffbf7b9d513018811',
    '17f8da9dd304b2b0181146db2bd378f392bfa63ac1408e0f45c62daa433fa5e9':
        'bcb4c5b6f58af6c3b2010ede4e27e392dddcbae2eb46d1ec0acb5f6c2d7c5350',
    '2744916651a6a961da99029cc746e1a1c80543a2e8c5a5411cd0b0f3e424d632':
        '0255132e0a1d1fb7851d86944304b6e0f4d230fcfef6bbe13aee701c89416071',
    '7f2dc3c115cb9df1571547a9684b58e3d04ac34fba27160b0a939d9464635bfb':
        '9abfef1a2331b4dbaae7477bae593f85c7c1417010c6fe9573f2ae31ee4ca729',
    '4889c537a4d9245e9ed978f8332c2e58477c20fb65782bf7439569969149f83c':
        '97b0040242c85bc293a7455088aa80d6361f575879effff2a6b9dc98c9fedf25',
    '10187426491b7dba3a0d851eff3789d4b42a7e232a69f0e0b7d506752a9c4436':
        'bd363932423a7e8d1cb048fe8295a7fcecb1e2a682af0dc6d9c97620f06d17e2',
    'f23817aeaf77fe4168b7403f6366128c4a6302866fe6eb8ed2a5dc7cab42538a':
        'cb1b98dde00d6498bcc987a9155cf620ba6e6355e9f681ffade09c42fb86d424',
    '472d6ad7162e9634efa07e17e4177960b7b7d58fb828b9b9dc25f081ce16d3b5':
        '37ced6d1e7bbc479caf0dd2d808c12b171d2e7a5bbda483bcea1e26245d1c819',
    'edc93c3ee599274c61cb2cfb8ec8c3d0e991a60044650a3e2ad9263776e5f820':
        '01cca919a6941f2116d479e42cc73ae72dd147054b532ca555101cf0a67ea53e',
}
# Per reviewed name block, the count of additional runs inside the
# same original quotation. The source must have had exactly one opening
# and one closing quote, only [l] separators and a final [p] on that line.
# Never infer the span from punctuation that translators can change.
_CONTINUATIONS = {
    'cb45fd4b6ffea58d8e160205dbbcf23e3ccc52cea7abc6f6fe5ab33412a1f7b5': (
        '000111100020010030111030001101101100301010100000101101112110101000110111103110002100'
        '0000012201201110211121101100000010'
    ),
    '01eefca4edd5c95813f8060c240dc744fd3f9c139637c810af029f1ebfea7dbf': (
        '010100110000021121100211112120000000102020011230000011130001020011100001110100002120'
        '030211021010001000001010312020100100010200100010001001'
    ),
    'be7e73db879b50fecd8ba762e090df3428a33e5949f88c4ffbf7b9d513018811': (
        '010220110001100100111210100001300110000002110102011120210120112020100002001211002012'
        '100100111000000020122101010102100302110001012011111100014031201101001000211011203210'
        '021110001103100000101211021000000100101120100200020021101002000001100010101111000100'
        '000'
    ),
    'bcb4c5b6f58af6c3b2010ede4e27e392dddcbae2eb46d1ec0acb5f6c2d7c5350': (
        '01110000001101101000210020000100011010110010002010000000100011010011001010011'
    ),
    '0255132e0a1d1fb7851d86944304b6e0f4d230fcfef6bbe13aee701c89416071': (
        '010020000100011200032003102201011000000001012210103111211100110011000000200020000023'
        '2031000011000100'
    ),
    '9abfef1a2331b4dbaae7477bae593f85c7c1417010c6fe9573f2ae31ee4ca729': (
        '001011001002201100110200000022011100000031110011000120101001101111200101202021010100'
        '21010101010011112111000310210110'
    ),
    '97b0040242c85bc293a7455088aa80d6361f575879effff2a6b9dc98c9fedf25': (
        '001000311000012011010100003022001011200030211011001101001001010100100011210210102300'
        '000021221110121011010211112201010100110220211030113011010000010111100101110111001110'
        '110200000100111100102100000000101000001101101010000000100010020011000101001101'
    ),
    'bd363932423a7e8d1cb048fe8295a7fcecb1e2a682af0dc6d9c97620f06d17e2': (
        '021000040'
    ),
    'cb1b98dde00d6498bcc987a9155cf620ba6e6355e9f681ffade09c42fb86d424': (
        '101000001000100001121101110120110000011020002001111'
    ),
    '37ced6d1e7bbc479caf0dd2d808c12b171d2e7a5bbda483bcea1e26245d1c819': (
        '000111020000200000000210200110100200111030000101020010000100010000100000000101010010'
        '01000001020000000200030002000001101100001011'
    ),
    '01cca919a6941f2116d479e42cc73ae72dd147054b532ca555101cf0a67ea53e': (
        '111000101000311011112201110011110201102010001100001100112001022000011010002201022300'
        '100120101000100200002011010200301021010010330000002101000011111010101100100001121002'
        '10110100200012201310011200210101020110100101001310111002101010002220212100'
    ),
}
_NAME_FIELD = re.compile(r'＜([A-Za-z]+(?: [A-Za-z]+)*)＞')
_BEFORE_NAME = '[nowait]\\\r\n'
_AFTER_NAME = '\r\n[endnowait]\\\r\n'


# Additional ranges reviewed against the original single-line quotations.
# The same immutable layout and name-block hashes pin the zero-based head
# ordinals. Width counts additional visible runs through the closing quote.
# The two indeterminate cases (newline, missing [p]) remain unbound.
_VISUAL_CONTINUATIONS = {
    'cb45fd4b6ffea58d8e160205dbbcf23e3ccc52cea7abc6f6fe5ab33412a1f7b5': {
        11: 3, 43: 1, 45: 1, 46: 2, 63: 1, 84: 3, 110: 1,
    },
    '01eefca4edd5c95813f8060c240dc744fd3f9c139637c810af029f1ebfea7dbf': {
        51: 2, 70: 4, 83: 2, 95: 1, 96: 1, 101: 2,
    },
    'be7e73db879b50fecd8ba762e090df3428a33e5949f88c4ffbf7b9d513018811': {
        0: 2, 35: 1, 68: 2, 97: 2, 99: 2, 106: 1, 108: 2, 112: 3, 115: 3,
        155: 3, 168: 2, 225: 4, 239: 2, 241: 2,
    },
    '0255132e0a1d1fb7851d86944304b6e0f4d230fcfef6bbe13aee701c89416071': {
        58: 2, 63: 1, 81: 1,
    },
    '9abfef1a2331b4dbaae7477bae593f85c7c1417010c6fe9573f2ae31ee4ca729': {
        27: 1, 30: 1, 50: 1, 80: 2,
    },
    '97b0040242c85bc293a7455088aa80d6361f575879effff2a6b9dc98c9fedf25': {
        11: 2, 15: 1, 20: 1, 45: 1, 60: 2, 67: 2, 69: 3, 102: 2, 104: 1,
        140: 1, 191: 1, 193: 2, 195: 1, 223: 1, 227: 3, 244: 1,
    },
    'cb1b98dde00d6498bcc987a9155cf620ba6e6355e9f681ffade09c42fb86d424': {
        13: 1, 14: 2,
    },
    '37ced6d1e7bbc479caf0dd2d808c12b171d2e7a5bbda483bcea1e26245d1c819': {
        42: 1, 54: 2, 67: 1, 68: 1, 98: 1,
    },
    '01cca919a6941f2116d479e42cc73ae72dd147054b532ca555101cf0a67ea53e': {
        27: 1, 47: 1, 49: 2, 65: 2, 73: 1, 83: 2, 89: 3, 95: 2, 102: 2,
        122: 3, 165: 3, 179: 2, 187: 2, 196: 1, 202: 1, 231: 1, 241: 1,
    },
}
_VISUAL_GAP = re.compile(
    r' *\[l\](?:'
    r'(?:\[wrap text="　"\]　)?\[backlay\]'
    r'(?:\[p?image storage="[A-Za-z0-9]+-[A-Za-z0-9]+" layer=[012] page=back'
    r'(?: dx=-1|(?: top=[0-9]{1,3})? left=-?[0-9]{1,3})?\]){1,3}'
    r'\[trans method="crossfade" time=[25]00\]\[wt\](?: \.\.\.\[l\])?'
    r'|\[pimage storage="[A-Za-z0-9]+-[A-Za-z0-9]+" layer=1 page=fore\]'
    r')? *')


def parse_labeled(raw, config):
    return _parse_labeled(raw, config, extended=False)


def parse_extended(raw, config):
    return _parse_labeled(raw, config, extended=True)


def _parse_labeled(raw, config, *, extended):
    encoding = _settings(config)
    _require(encoding == 'utf-16-le')
    base = _parse(raw, encoding)
    text, _ = _decode(raw, encoding)
    _require('\0' not in text)
    layout, labels, heads = [], [], {}
    units, spans, indents = [], [], []
    previous = 0
    for i, unit in enumerate(base.units):
        left, right = base.state.spans[i]
        gap = text[previous:left]
        layout.extend((gap, '\0'))
        previous = right
        if gap.endswith(_BEFORE_NAME):
            match = _NAME_FIELD.fullmatch(unit.source)
            _require(match and len(match[1]) <= 64 and not base.state.indents[i]
                     and i + 1 < len(base.units) and i not in heads)
            following = base.state.spans[i + 1][0]
            _require(text[right:following] == _AFTER_NAME)
            heads[i + 1] = match[1]
            labels.append(text[left:right])
    layout.append(text[previous:])
    fingerprint = sha256(''.join(layout).encode()).hexdigest()
    digest = sha256('\n'.join(labels).encode()).hexdigest()
    widths = _CONTINUATIONS.get(digest, '')
    _require(labels and len(labels) == text.count('[nowait]') == text.count('[endnowait]')
             and _REMEMBRANCE.get(fingerprint) == digest and len(widths) == len(heads))
    speakers = dict(heads)
    ranges = _VISUAL_CONTINUATIONS.get(digest, {}) if extended else {}
    for ordinal, ((head, name), width) in enumerate(zip(heads.items(), widths, strict=True)):
        _require(width in '01234')
        additional = ranges.get(ordinal, 0)
        if additional:
            _require(width == '0' and 1 <= additional <= 4)
        last = head + (additional or int(width))
        _require(last < len(base.units))
        for i in range(head + 1, last + 1):
            gap = text[base.state.spans[i - 1][1]:base.state.spans[i][0]]
            _require(i not in speakers and i + 1 not in heads)
            if additional:
                _require(_VISUAL_GAP.fullmatch(gap) and (
                    not base.state.indents[i] or (additional == 1 and gap == '[l]')))
            else:
                _require(not base.state.indents[i] and re.fullmatch(r' *\[l\] *', gap))
            speakers[i] = name
        if last != head:
            end = base.state.spans[last][1]
            _require(re.compile(r' *\[p\]').match(text, end))
    for i, unit in enumerate(base.units):
        if i + 1 in heads:
            continue
        units.append(replace(unit, order=len(units), speaker=speakers.get(i)))
        spans.append(base.state.spans[i])
        indents.append(base.state.indents[i])
    state = _State(base.state.digest, encoding, tuple(spans), tuple(indents))
    return Document(_FORMAT, raw, tuple(units), state)


def render_labeled(doc, translations, config):
    return _render(doc, translations, config, parse_labeled)


def render_extended(doc, translations, config):
    return _render(doc, translations, config, parse_extended)


def render(doc, translations, config):
    return _render(doc, translations, config, parse)


def _render(doc, translations, config, parser):
    if type(doc) is not Document or not isinstance(translations, Mapping):
        raise FormatError('snapshot', 'Expected a KAG wrap document')
    checked = parser(doc.raw, config)
    if not _matches(doc, checked):
        raise FormatError('snapshot', 'KAG wrap document has changed')
    keys = {u.key: u for u in checked.units}
    edits, patches = {}, {}
    total = 0
    for key in translations:
        if type(key) is not str or len(key) > 48 or key not in keys or key in edits:
            raise FormatError('unknown_key', 'Unknown or duplicate KAG wrap text key')
        value = translations[key]
        if type(value) is not str or len(value) > _MAX_RUN:
            raise FormatError('text', 'Expected a bounded KAG wrap string')
        edits[key] = value
        if value != keys[key].source:
            replacement = _wrap(value, checked.state.indents[keys[key].order])
            total += len(replacement)
            if total > _MAX_BYTES:
                raise FormatError('limit', 'KAG wrap edits exceed the byte budget')
            patches[keys[key].order] = replacement
    if not _matches(doc, checked):
        raise FormatError('snapshot', 'KAG wrap document changed while reading translations')
    if not patches:
        return checked.raw
    text, bom = _decode(checked.raw, checked.state.encoding)
    parts, last = [], 0
    for order in sorted(patches):
        start, stop = checked.state.spans[order]
        parts.extend((text[last:start], patches[order]))
        last = stop
    parts.append(text[last:])
    try:
        result = bom + ''.join(parts).encode(checked.state.encoding)
    except UnicodeError as error:
        raise FormatError('encoding', 'Translation cannot be represented in the original encoding') from error
    fresh = parser(result, config)
    if fresh.state.indents != checked.state.indents or len(fresh.units) != len(checked.units) or any(
            old.key != new.key or old.speaker != new.speaker or edits.get(old.key, old.source) != new.source
            for old, new in zip(checked.units, fresh.units, strict=True)):
        raise FormatError('structure', 'Translation changed KAG wrap layout or speaker bindings')
    return result
