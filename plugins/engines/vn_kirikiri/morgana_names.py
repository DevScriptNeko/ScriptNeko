# SPDX-License-Identifier: GPL-3.0-only
"""Pinned display names in the reviewed KAG speaker macros. No TJS evaluation."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit

PATH = 'scenario/macro.ks'
DIALECT = 'morgana-names-v1'
# History text includes fixed spaces and dashes. _valid limits the label itself.
_LITERAL = re.compile(r'[ \t]+(name|txt)="([^"\r\n]{1,128})"')
# These signatures cover the entire macro file, masking only the literal
# labels. They include the order of the speaker IDs and shared-label groups.
_PINS = frozenset((
    '06043ba9eb6aec7de846786964a43b835ee0d0cce9e0fdcc02b28670556c3fb2',
    '2fafdff895fbf4995c117f6ed08b94a5110fe396b1998eac179ad3d210e4fad8',
    '4ae53fe464b886fef0f156f9aa15617e46a98b7ea05414b085df33966a466027',
    '644de76fb6accd0f6853b145b15f03af75071dcad07d8d0c9804f516bb0a4c19',
    '859c7fd4cb496c7aede4a58af2465f78cf359d5b69c7f8a88a860f83eee9a04e',
    '8625f4858086b8b32e5084e5c191a0cb6401e6574e012df2f516e8f4edb43839',
    '86d0864e850a8a3d0bce04825d008f9c6179a62074eacde80e129d78a78dc703',
    '9df117634240363f5dea797aa069cdc24604390fac2bccedab809bd1208117a0',
    '9f98492e2df77cb5e3cb0318f2342602d88f0be7664320e4b7969c17804f77f6',
    'a7219af80f0b2d2c761f41118f05d048c114f72947ac80c28b02f0a5d43601fb',
    'df1374e1e03965a0a1866bb2862a04c239ef31062a09d87dcfb6f7741a011512',
    'e5200c53ecdb65eb0e1d90580a5bdc985741f223f7f1a21958869378f7a6f01a',
    'f9019d83d481481a34ede503d1ea66dce1150f5e418f8acd0ed34eae9136eb99',
))


@dataclass(frozen=True)
class _State:
    speakers: tuple
    spans: tuple
    pin: str


def _check(ok):
    if not ok:
        raise FormatError('structure', 'Expected the original speaker macros and literal name fields')


def _valid(value):
    return (type(value) is str and 0 < len(value) <= 96 and value.strip() == value
            and not value.startswith('&') and any(c.isalnum() for c in value)
            and all(c in " .?？’,-·'!&،，！" or unicodedata.category(c)[0] in 'LMN' for c in value))


def _field(line, ids, story):
    name = story._NAME.match(line)
    if not name or (key := name[1] or name[2]) not in ids:
        return None
    tags = [t for t in story._TAG.finditer(line) if t[1] in ('draw_name', 'hisout')]
    _check(len(tags) == 1)
    tag = tags[0]
    history = tag[1] == 'hisout'
    match = _LITERAL.match(tag[2])
    _check(match and match[1] == ('txt' if history else 'name'))
    start = tag.start(2) + match.start(2)
    end = tag.start(2) + match.end(2)
    # Check the immutable macro syntax separately from the translated
    # label, which can use scripts and combining marks absent in stock.
    _check(story._speaker_definition(line[:start] + 'A' + line[end:]) == key)
    if history:
        _check(len(match[2].strip()) >= 5 and match[2].strip().startswith('- ') and match[2].strip().endswith(' -'))
        start = line.index('-', start, end) + 1
        end = line.rindex('-', start, end)
    start += len(line[start:end]) - len(line[start:end].lstrip())
    end = start + len(line[start:end].rstrip())
    _check(_valid(line[start:end]))
    return key, start, end


def _collect(raw, speakers):
    from . import morgana as story
    _check(type(raw) is bytes and 0 < len(raw) <= 512 * 1024 and speakers)
    text = story._decode(raw)
    ids, seen = set(speakers), set()
    # One damaged declaration in the Korean text repeats a later ID.
    # Preserve both occurrences without assuming which definition wins.
    for row, line in enumerate(text.splitlines(), 1):
        if (row in story._MACRO_OPAQUE and sha256(line.encode()).hexdigest() == story._MACRO_OPAQUE[row]
                and (name := story._NAME.match(line.lstrip(' \t')))):
            ids.discard(name[1] or name[2])
    offset = pos = 0
    template, spans, units = [], [], []
    labels = {}
    for physical in text.splitlines(keepends=True):
        _check(len(physical) <= story._MAX_LINE)
        line = physical.rstrip('\r\n').lstrip(' \t')
        field = _field(line, ids, story)
        if field:
            name, left, right = field
            _check(name not in seen)
            seen.add(name)
            caption = line[left:right]
            origin = offset + len(physical) - len(physical.lstrip(' \t'))
            start, end = origin + left, origin + right
            # Distinct spellings that normalize to the same name must not
            # collapse separate entries or split a shared original caption.
            index = labels.setdefault(unicodedata.normalize('NFC', caption), len(labels))
            if index == len(units):
                units.append(Unit(key='name-' + name, order=index, source=caption))
            _check(units[index].source == caption)
            spans.append((start, end, index))
            template.extend((text[pos:start], f'\0{index}\0'))
            pos = end
        offset += len(physical)
    _check(seen == ids)
    template.append(text[pos:])
    pin = sha256(''.join(template).encode('utf-8')).hexdigest()
    return Document(story._FORMAT, raw, tuple(units), _State(speakers, tuple(spans), pin))


def parse(raw, speakers):
    doc = _collect(raw, speakers)
    _check(doc.state.pin in _PINS)
    return doc


def render(doc, translations, speakers):
    _check(type(doc) is Document and isinstance(translations, Mapping))
    before = parse(doc.raw, speakers)
    _check(doc == before and type(doc.api_version) is int)
    keys = {u.key for u in before.units}
    edits = {}
    for key in translations:
        _check(type(key) is str and key in keys and key not in edits)
        value = translations[key]
        _check(_valid(value))
        edits[key] = value
    _check(doc == before and type(doc.api_version) is int)
    labels = [edits.get(u.key, u.source) for u in before.units]
    parts = []
    pos = 0
    text = before.raw[2:].decode('utf-16-le')
    for start, end, index in before.state.spans:
        parts.extend((text[pos:start], labels[index]))
        pos = end
    parts.append(text[pos:])
    output = b'\xff\xfe' + ''.join(parts).encode('utf-16-le')
    fresh = parse(output, speakers)
    _check(fresh.state.pin == before.state.pin and [u.source for u in fresh.units] == labels)
    return output
