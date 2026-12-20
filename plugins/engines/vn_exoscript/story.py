# SPDX-License-Identifier: GPL-3.0-only
"""Edit paired English EXO source and EXOC choices without rebuilding commands."""
from collections import Counter
from collections.abc import Mapping
from struct import pack, unpack_from, iter_unpack
import re
from scriptneko.sdk import Document, Unit, FormatError
from .wire import MAX, Tree, check, encode
from .alignment import SHAPES, MIRRORS


MAGIC = b'SNEX1'
BOM = b'\xef\xbb\xbf'
ROLE = re.compile(r'~set\s+speaker\s*=\s*([a-z0-9_]+)', re.I)
CONTROLS = re.compile(r'\[[^\[\]]*\]|\{[^{}]*\}|\\[nr]|<[/a-zA-Z][^<>]*>|[\[\]{}|_~]|//|/\*|\*/')
PREFIX = 'Exocolonist_Data/StreamingAssets/'


def pair(body, cache):
    check(type(body) is bytes and type(cache) is bytes and 0 < len(body) <= MAX and 0 < len(cache) <= MAX, 'Invalid script pair')
    return MAGIC + pack('<I', len(body)) + body + cache


def split(raw):
    check(type(raw) is bytes and len(MAGIC) + 4 < len(raw) and raw.startswith(MAGIC), 'Expected a script pair')
    offset = len(MAGIC) + 4
    size = unpack_from('<I', raw, len(MAGIC))[0]
    check(0 < size <= MAX and 0 < len(raw) - size - offset <= MAX, 'Invalid pair extents')
    return raw[offset:offset+size], raw[offset+size:]


def decode(data):
    check(type(data) is bytes and 0 < len(data) <= MAX, 'Invalid native file size')
    try:
        text = data.decode('utf-8-sig')
    except UnicodeError as exc:
        raise FormatError('encoding', 'Invalid UTF-8') from exc
    check('\0' not in text, 'NUL in source')
    return text


def signatures(value):
    """Distinguish expressions from visible grammar and random alternatives."""
    result = []
    for m in CONTROLS.finditer(value):
        tag = m[0]
        if tag.startswith('[') and len(tag) > 2:
            body = tag[1:-1]
            if body.lower().startswith(('if ', 'if!', 'elseif ', 'else ')):
                # Inline conditions or random choices include editable output.
                part = re.match(r'^([^?:]+)([?:])(.*)$', body)
                if part:
                    tag = ('expression', part[1], part[2], delimiters(part[3]))
            elif '|' in body:
                tag = ('grammar', delimiters(body))
        result.append(tag)
    return tuple(result)


def delimiters(s):
    return ''.join(ch for ch in s if ch in '|_~:={}<>/')


def visible(value):
    data = CONTROLS.sub('', value)
    if any(ch.isalpha() for ch in data):
        return True
    return any(isinstance(x, tuple) for x in signatures(value))


def editable(old, text):
    check(type(text) is str and 0 < len(text) <= 65535 and text == text.strip()
          and text.isprintable() and signatures(text) == signatures(old)
          and visible(text), 'Keep tags, placeholders, arguments and line boundaries intact')
    return text


def replace(data, edits):
    out = []
    last = 0
    size = len(data)
    for start, end, value in edits:
        check(last <= start < end <= len(data), 'Overlapping field positions')
        size += len(value) - (end - start)
        check(size <= MAX, 'Replacement is too large')
        out.extend((data[last:start], value))
        last = end
    out.append(data[last:])
    return data[:0].join(out)


def utf8(raw, text):
    try:
        result = (BOM if raw.startswith(BOM) else b'') + text.encode('utf8')
    except UnicodeError as exc:
        raise FormatError('encoding', 'Invalid Unicode text') from exc
    check(len(result) <= MAX, 'Native file exceeds size limit')
    return result


def leafs(text):
    rows = []
    speakers = Counter()
    comment = False
    offset = 0
    for number, line in enumerate(text.splitlines(True), 1):
        origin = offset
        offset += len(line)
        check(number <= 50000, 'Too many lines')
        line_text = line.strip()
        if line_text.startswith('/*'):
            comment = True
        if comment:
            if '*/' in line_text:
                comment = False
            continue
        value = line_text.partition('//')[0].strip()
        if not value or value == '-' or value[0] in '~=>':
            role = ROLE.fullmatch(value)
            if role:
                speakers[role[1].lower()] += 1
            continue
        kind = 'line'
        if value[0] == '*':
            value = value.strip('*').strip()
            if not value or value.startswith('='):
                continue
            kind = 'choice'
        start = origin + line.index(value)
        rows.append((number, kind, value, start, start + len(value)))
    check(not comment, 'Open block comment')
    return rows, speakers


def analyze(raw, name):
    source, cache = split(raw)
    text = decode(source)
    rows, roles = leafs(text)
    tree = Tree(cache).read()
    check(Counter(x.lower() for x in tree.roles) == roles, 'Speaker declarations disagree')
    sizes = [k[0] for k in iter_unpack('<H', bytes.fromhex(SHAPES[name]))]
    mirrors = MIRRORS.get(name, {})
    check(len(sizes) == len(tree.fields), 'Unexpected compiled field count')
    result = []
    compiled = []
    starts = {}
    used = 0
    for j, (kind, start, end, val, owner) in enumerate(tree.fields):
        count = sizes[j]
        if count:
            first = used
            starts[j] = first
            used += count
        elif j in mirrors:
            ref = mirrors[j]
            check(ref in starts and tree.fields[ref][3] == val and tree.fields[ref][0] == kind
                  and tree.fields[ref][4] == owner, 'Inconsistent expanded snippet')
            first = starts[ref]
            count = sizes[ref]
        else:
            check(kind == 'choice', 'Unknown generated result')
            continue
        check(first + count <= len(rows), 'Truncated source')
        pos = 0
        spans = []
        for i in range(first, first + count):
            number, role, payload, lo, hi = rows[i]
            while pos < len(val) and val[pos].isspace():
                pos += 1
            check(role == kind and val.startswith(payload, pos), 'Raw story and compiled text differ')
            if visible(payload):
                key = f'{kind}-{number:05d}'
                spans.append((key, pos, pos + len(payload)))
                if j not in mirrors:
                    result.append((Unit(key, payload, speaker=owner, order=len(result)), lo, hi))
            pos += len(payload)
        check(not val[pos:].strip(), 'Unaccounted compiled text')
        if spans:
            compiled.append((val, start, end, spans))
    check(used == len(rows) and result, 'Unaccounted source text')
    return result, compiled


def story_config(config):
    check(isinstance(config, Mapping) and set(config) == {'script'} and type(config['script']) is str
          and config['script'] in SHAPES, 'Unknown Exoscript table')
    return config['script']


class Story:
    api_version = 1
    format_id = 'vn_exoscript:story'
    version = '1.0.0'

    def validate_config(self, config):
        story_config(config)

    def parse(self, raw, config):
        name = story_config(config)
        rows, _ = analyze(raw, name)
        return Document(self.format_id, raw, tuple(row[0] for row in rows), name)

    def render(self, document, translations, config):
        check(type(document) is Document and isinstance(translations, Mapping), 'Expected a translation map')
        name = story_config(config)
        rows, records = analyze(document.raw, name)
        check(document.format_id == self.format_id and document.state == name
              and tuple(r[0] for r in rows) == document.units and set(translations) <= {u.key for u in document.units},
              'Invalid document or key')
        original, compiled = split(document.raw)
        translated = {}
        edits = []
        for u, lo, hi in rows:
            value = translations.get(u.key, u.source)
            if value == u.source:
                continue
            editable(u.source, value)
            check(not value.startswith(('*', '=', '~', '>')) and not value.endswith('*') and value != '-',
                  'New command marker is forbidden')
            edits.append((lo, hi, value))
            translated[u.key] = value
        if not edits:
            return document.raw
        changed = utf8(original, replace(decode(original), edits))
        changes = []
        for body, start, end, spans in records:
            patch = [(i, j, translated[k]) for k, i, j in spans if k in translated]
            if patch:
                changes.append((start, end, encode(replace(body, patch))))
        rebuilt = pair(changed, replace(compiled, changes))
        new = self.parse(rebuilt, config)
        check([(u.key, u.source, u.speaker) for u in new.units] ==
              [(u.key, translated.get(u.key, u.source), u.speaker) for u in document.units],
              'Unexpected text or speaker change')
        return rebuilt
