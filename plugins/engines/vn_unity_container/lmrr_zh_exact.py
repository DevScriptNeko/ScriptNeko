# SPDX-License-Identifier: GPL-3.0-only
"""LMRR zh-Hans 1.8: project only script-linked story records, retaining 1.7 framing."""
import csv
from dataclasses import replace
from hashlib import sha256
from io import StringIO

from scriptneko.sdk import Document, FormatError, Unit

from .love_money_ch_text import RecoveredChineseText, canonical_recovered
from .love_money_locales import RecoveredChineseStory, RecoveredLocalePackage, RecoveredLocaleText
from .love_money_named import checked_names, split
from .love_money_text import SCENARIO_ROW, Span, parse, project, render_native, unpack
from .simple_textasset import decode


# SHA256 of native script -> (zero-based CSV index, key, stock row SHA256 incl. CRLF).
_QUOTED = {
    '242f45f2f28ef9abdb34401a7d45c739ce310161ba54e0ed581420c6c5cc7b43': (
        101, 'text18658', '667407b3473fccc19a4554379897a8bf729bb1a9ccc46cc280a62ea275a8f8a6'),
    'f1103aa5d9724fe75284fe17584ede01ee6431d59ef448f129407cb0fef7699c': (
        1256, 'text23455', '26744254cd9fe1306d6d75ea9f1eeb9f3f6369e95735a4c1f51656e6d7fe9482'),
}
_TAIL = '4740255f6094fa9d89880f2afcdf0ab5545b8013b8a0f06d5081863d08bec100'


def _exact(native, scenario, spec):
    pos, key, digest = spec
    doc = parse(project(native, scenario))
    source, _, spans = doc.state
    entries = list(zip(doc.units, spans, strict=True))
    roles = [(m[1], m[2]) for m in SCENARIO_ROW.finditer(decode(scenario).text)]
    lines = source.text.split('\n')
    extra = key == 'text23455'
    if len(lines) != len(roles) + extra + 1 or lines[-1] or roles[pos] != (key, None):
        raise FormatError('identity', 'Unexpected Chinese source record count or role')
    line = lines[pos] + '\n'
    if not line.startswith(key + ';') or not line.endswith('\r\n'):
        raise FormatError('identity', 'Unexpected Chinese quoted row position')
    start = sum(len(item) + 1 for item in lines[:pos])
    span = Span(start + len(key) + 1, start + len(line) - 2)
    if sha256(line.encode()).hexdigest() == digest:
        # The stock value contains two literal quote characters. Only this
        # exact wire form is exceptional. Edited cells use normal safe CSV.
        ((_, cell),) = csv.reader(StringIO(line, newline=''), delimiter=';', strict=True)
        entries.insert(pos, (Unit(key, cell[1:-1], order=pos), span))
    if extra:
        if (not entries or entries[-1][0].key != 'text23488'
                or sha256((lines[-2] + '\n').encode()).hexdigest() != _TAIL):
            raise FormatError('identity', 'Unlinked Chinese tail must remain unchanged')
        entries.pop()
    if [(u.key, u.speaker) for u, _ in entries] != roles or entries[pos][1] != span:
        raise FormatError('identity', 'Chinese source keys, spans or roles differ')
    return replace(doc, units=tuple(replace(u, order=i) for i, (u, _) in enumerate(entries)),
                   state=(source, scenario, tuple(s for _, s in entries)))


def _canonical(before, after, scenario):
    spec = _QUOTED.get(sha256(scenario).hexdigest())
    if not spec:
        return canonical_recovered(before, after, scenario)
    old = _exact(before, scenario, spec)
    new = _exact(after, scenario, spec)
    edits = {b.key: b.source for a, b in zip(old.units, new.units, strict=True)
             if a.source != b.source}
    if render_native(old, edits) != after:
        raise FormatError('snapshot', 'Unexpected bytes outside edited Chinese cells')


class _ExactChineseText(RecoveredChineseText):
    def parse(self, raw, config):
        self.validate_config(config)
        names, body = split(raw)
        native, scenario = unpack(body)
        spec = _QUOTED.get(sha256(scenario).hexdigest())
        if not spec:
            return super().parse(raw, config)
        labels = checked_names(names, locale='ch')
        doc = _exact(native, scenario, spec)
        try:
            units = tuple(replace(u, speaker=labels[u.speaker]) if u.speaker else u
                          for u in doc.units)
        except KeyError as exc:
            raise FormatError('identity', 'Missing native Chinese source role') from exc
        return Document(self.format_id, raw, units, (names, scenario, doc, ()))


class ExactLocaleText(RecoveredLocaleText):
    format_id = 'vn_unity_container:lmrr-zh-exact-story-text'
    variant = 'lmrr-zh-exact-story-v1'

    def resolve(self, raw):
        head, body, adapter, cfg = super().resolve(raw)
        if isinstance(adapter, RecoveredChineseText):
            adapter = _ExactChineseText()
        return head, body, adapter, cfg


class _ExactStory(RecoveredChineseStory):
    validate_story = staticmethod(_canonical)


class ExactLocalePackage(RecoveredLocalePackage):
    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        self.choices['zh-Hans'].story = _ExactStory(cancellation)
