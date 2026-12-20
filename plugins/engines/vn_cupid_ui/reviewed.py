# SPDX-License-Identifier: GPL-3.0-only
"""English TAT text, keeping position prefixes and native line delimiters out of edits."""
from collections.abc import Mapping
from hashlib import sha256
import re
import unicodedata

from scriptneko.sdk import Document, Unit, FormatError

POSITION = re.compile(r'#P\([0-9]{1,5}, *[0-9]{1,5}\)')
TOKENS = re.compile(r'\$\{[A-Za-z0-9_]+\}|#[A-Za-z0-9_]+|\$[A-Za-z0-9_]*|[%#\\\[\]{}]')
END = re.compile(r'(?:<(?:SoundLoad|SoundRun|ImageMove)(?: [^<>]*)?>)*<KW>'
                 r'(?:<WinClear ON>)?(?:<(?:SaveRestorePoint|Update)(?: [^<>]*)?>)?')
PLACED = re.compile(r'<(?:SaveRestorePoint|WinClear)(?: [^<>]*)?>')


# Only the third, comma-delimited field is editable. The first two select a branch.
CHOICE = re.compile(r'<SltAdd +([0-9]+), *([A-Za-z0-9_-]+), *([^<>,\s](?:[^<>,]*[^<>,\s])?)>')
MARKER = re.compile(r'//---\u25c6mes_[0-9]+(?:#KW)?')


def require(ok):
    if not ok:
        raise FormatError('structure', 'Preserve TAT command syntax, positions and line breaks')


def extract(raw):
    require(type(raw) is bytes and len(raw) <= 2**20 and raw.startswith(b'\xef\xbb\xbf'))
    try:
        parts = raw.decode('utf-8-sig').splitlines(keepends=True)
    except UnicodeError:
        raise FormatError('structure', 'Invalid UTF-8') from None
    require(len(parts) <= 80000)
    rows = []
    pending = []
    actor = ''
    comment = False
    for i, part in enumerate(parts):
        line = part.rstrip('\r\n')
        s = line.strip()
        if s in ('/*', '*/'):
            require((s == '/*') != comment)
            comment = not comment
            pending.clear()
            actor = ''
            continue
        if comment:
            continue
        if s.startswith('｛') and s.endswith('｝'):
            actor = s[1:-1]
            pending.clear()
            continue
        if not s or s.startswith('//'):
            pending.clear()
            continue
        if s.startswith('<SltAdd '):
            choice = CHOICE.fullmatch(s)
            require(choice is not None)
            start = len(line) - len(line.lstrip()) + choice.start(3)
            rows.append((((i, start, choice[3]),), ''))
            pending.clear()
            actor = ''
            continue
        lead = POSITION.match(line)
        start = lead.end() if lead else 0
        body, mark, tail = line[start:].partition('<')
        suffix = mark + tail
        # Retain a stock unterminated WinClear suffix literally.
        kw = END.fullmatch(suffix.rstrip(' \t')) or suffix == '<KW><WinClear ON'
        if (s.startswith('[') or '>' in body or s.startswith('｛')
                or (suffix and not kw and not (lead and PLACED.fullmatch(suffix)))):
            pending.clear()
            actor = ''
            continue
        # Some message bodies end before a separate KW command or a choice.
        # The shipped source carries an explicit matching message-end marker.
        marked = (not lead and not suffix and body.strip() and i+1 < len(parts)
                  and MARKER.fullmatch(parts[i+1].strip()) is not None)
        if marked and body.endswith('#KW'):
            body = body[:-3]
        if body.strip():
            pending.append((i, start, body))
        if lead or kw or marked:
            if pending and len(pending) <= 9:
                rows.append((tuple(pending), actor))
            pending.clear()
            actor = ''
    require(not comment and 0 < len(rows) <= 10000)
    return parts, rows


class ReviewedTat:
    format_id = 'vn_cupid_ui:tat'
    version = '1.0.0'
    api_version = 1

    def validate_config(self, c):
        require(isinstance(c, Mapping) and not c)

    def parse(self, raw, c):
        self.validate_config(c)
        _, rows = extract(raw)
        units = tuple(Unit(key=f'line-{spans[0][0]}', source='\n'.join(x[2] for x in spans),
                           speaker=actor, order=number) for number, (spans, actor) in enumerate(rows))
        return Document(self.format_id, raw, units, sha256(raw).digest())

    def render(self, document, translations, c):
        require(type(document) is Document and isinstance(translations, Mapping))
        original = self.parse(document.raw, c)
        require(original == document and original.state == document.state
                and set(translations) <= {u.key for u in original.units})
        parts, rows = extract(document.raw)
        size = len(document.raw)
        for unit, (spans, _) in zip(original.units, rows, strict=True):
            target = translations.get(unit.key, unit.source)
            require(type(target) is str)
            if target == unit.source:
                continue
            require(len(target) <= 8192 and target.count('\n') == len(spans)-1)
            for (i, start, old), new in zip(spans, target.split('\n'), strict=True):
                if old == new:
                    continue
                require(new.strip() and not new.lstrip().startswith(('//', '/*', '*/', '[', '#P('))
                        and not any(ch in '<>｛｝' or unicodedata.category(ch).startswith('C')
                                    or ch in '\u2028\u2029' for ch in new))
                if parts[i].lstrip().startswith('<SltAdd '):
                    require(',' not in new and new == new.strip())
                require(old.endswith('#KW') == new.endswith('#KW'))
                require(TOKENS.findall(old) == TOKENS.findall(new))
                size += len(new.encode()) - len(old.encode())
                require(size <= 2**20)
                parts[i] = parts[i][:start] + new + parts[i][start+len(old):]
        result = ''.join(parts).encode('utf-8-sig')
        after = self.parse(result, c)
        require([(u.key, u.speaker, u.source) for u in after.units] == [
            (u.key, u.speaker, translations.get(u.key, u.source)) for u in original.units])
        return result
