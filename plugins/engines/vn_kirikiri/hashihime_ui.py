# SPDX-License-Identifier: GPL-3.0-only
"""Reviewed literal labels and glossary fields in the three Hashihime locales.

Only verified glossary links are selected. Names, style tags, escapes, code,
newlines and every other byte remain pinned by the template and the stock
archive validator. No interpretation or execution of the scripts.
"""
from hashlib import sha256
import re

SAVE = 'scenario/save.ks'
WINDOW = 'system/MainWindow.tjs'
DIALOG = 'system/YesNoDialog.tjs'
GLOSSARY = 'system/Terms.tjs'
HEADING = 'system/TermsDialog.tjs'
TJS = frozenset((DIALOG, GLOSSARY, HEADING, WINDOW))
_TEMPLATES = {
    '07c6d34892437a860d3f0b8ec1265b1a8e5e68c80e014176f1bee00f37e42c26': 'scenario/save.ks',
    '37a3a496161a71bbf212b181538f06b51c48dd92d9f8f1faf688bb4b4e2e08d4': 'system/Terms.tjs',
    '63a715fd7075a52d13c9bf169099f2e8133a315a9bad2bc901996dc740fd4c0e': 'system/TermsDialog.tjs',
    '7e24f021839b1ac2b104a6a085c5169a67265346ee89379570e824b7fdfe00cf': 'system/Terms.tjs',
    '87a67833dce8bf8bc9e9b380125149a60bb522fae80b455395422f6a00b4c1d3': 'system/MainWindow.tjs',
    'bd909a5d25bb725fae2b5e3ca639d7e60cd1d1154af98d1d764849bf644c2007': 'system/YesNoDialog.tjs',
    'bf0e72479db54e0f535574759c8d489f7289afa35fada1e6add6fe1f6aad9ed4': 'system/TermsDialog.tjs',
    'f155507660553c77d031571d02e5b50fd2e75467a3258290b8d9328bc4608846': 'system/TermsDialog.tjs',
    'f61aa4cf6a0f67b16c4105a423f0c8c6a2e520ddd4a88d7478fad0f6fe2fe841': 'system/Terms.tjs',
}
# The exact ordered keys of each dictionary pin the unreferenced rows.
# Row numbers start at 1. Do not edit or infer alternate spellings.
_UNLINKED = {
    '6e49c17717cb1f3b60113081cf200a4a36d49b23215b763eb321aa8491a4be43': (17,),
    '72afffb3d63897264176ef51d8f31a668fa96c5ccde2a2c17a3c8fdde54a41b6': (18, 48, 51, 64),
    'baa802b473a59848aa32dbfb8185054c242674f22684b58a1ed1ab50a30fa52f': (17, 23),
}
_ROW = re.compile(r'  "([^"\\]{1,128})" => %\["type" => "([^"\\]{0,80})", "def" => "((?:[^"\\]|\\")+)"\],')
_STYLE = re.compile(r'\[/?i\]|\\"')
_TEXT = re.compile(r'"([^"\\]+)"')
_SAVE = re.compile(r"askYesNo\('([^'\\]+)'\)")
_SIMPLE = {
    SAVE: {240: ('save-overwrite',)},
    WINDOW: {510: ('quit',), 2203: ('return-title', 'return-caption')},
    DIALOG: {89: ('yes',), 99: ('no',), 175: ('caption',)},
}


def valid(key, value):
    limit = 80 if key.endswith('-category') else (512 if '-definition-' in key else 256)
    return (0 < len(value) <= limit and value.isprintable() and value == value.strip()
            and any(c.isalnum() for c in value) and not any(c in value for c in '"\\[]\x60@%\x24{}')
            and (key != 'ui-save-overwrite' or ("'" not in value and '&' not in value)))


def _glossary(lines):
    if not 5 <= len(lines) <= 132:
        return None
    rows = [_ROW.fullmatch(s.rstrip('\n')) for s in lines[3:-1]]
    if not all(rows):
        return None
    keys = '\0'.join(m[1] for m in rows)
    skip = _UNLINKED.get(sha256(keys.encode('utf-8')).hexdigest())
    if skip is None:
        return None
    offset = sum(map(len, lines[:3]))
    spans = []
    for i, hit in enumerate(rows, 1):
        if i not in skip:
            key = f'ui-term-{i}'
            if hit[2]:
                spans.append((key + '-category', offset + hit.start(2), offset + hit.end(2)))
            pos = hit.start(3)
            cut = [(m.start(), m.end()) for m in _STYLE.finditer(hit[0], pos, hit.end(3))]
            for j, (end, after) in enumerate([*cut, (hit.end(3), hit.end(3))], 1):
                value = hit[0][pos:end]
                clean = value.strip(' ')
                if clean:
                    start = offset + pos + len(value) - len(value.lstrip(' '))
                    spans.append((key + f'-definition-{j}', start, start + len(clean)))
                pos = after
        offset += len(lines[i + 2])
    return spans


def _simple(lines, name):
    specs = _SIMPLE.get(name)
    if name == HEADING:
        specs = {119 if len(lines) == 325 else 128: ('term-heading',)}
    if not specs:
        return None
    spans, offset = [], 0
    for i, line in enumerate(lines, 1):
        if i in specs:
            pattern = _SAVE if name == SAVE else _TEXT
            matches = list(pattern.finditer(line))
            if len(matches) < len(specs[i]):
                return None
            for key, hit in zip(specs[i], matches):
                spans.append(('ui-' + key, offset + hit.start(1), offset + hit.start(1) + len(hit[1].rstrip(' '))))
        offset += len(line)
    return spans


def _shape(text):
    if not 0 < len(text) <= 196608 or '\0' in text or '[np][er][hr]' in text:
        return None
    lines = text.splitlines(keepends=True)
    if any(len(line) > 8192 for line in lines):
        return None
    if text.startswith('// Auto-generated file.') and 'var term_dict = %[' in text:
        name, spans = GLOSSARY, _glossary(lines)
    else:
        name = {616: SAVE, 5893: WINDOW, 182: DIALOG, 325: HEADING, 352: HEADING}.get(len(lines))
        spans = _simple(lines, name)
    if not spans:
        return None
    start, parts = 0, []
    for key, left, right in spans:
        if left < start or not valid(key, text[left:right]):
            return None
        parts.extend((text[start:left], '\0'))
        start = right
    parts.append(text[start:])
    return name, tuple(spans), sha256(''.join(parts).encode('utf-8')).hexdigest()


def match(text):
    shape = _shape(text)
    if shape and _TEMPLATES.get(shape[2]) == shape[0]:
        return shape[:2]
    return None
