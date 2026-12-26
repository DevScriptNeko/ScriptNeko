# SPDX-License-Identifier: GPL-3.0-only
"""Static UTF-16LE confirmation text in reviewed Morgana menus.

Only literal spans are removed when checking the template. Line breaks,
escape sequences, spacing around the slot number, every expression and
the entire rest of the script are included in the hash. No evaluation.
"""
from hashlib import sha256
import re


_CONFIG = re.compile(r'^[ \t]*\[if exp="[^"\r\n]{1,128}askYesNo\(\x60"([^"\r\n]{1,520})\x60"\)"\][ \t]*\r?$',
                     re.MULTILINE)
_SAVE = re.compile(r'^[ \t]*(var prompt =|prompt \+=) "([^"\r\n]{1,260})";[ \t]*\r?$', re.MULTILINE)
_EMPTY = re.compile(r"^[ \t]*if\(str == ''\) str = '([^'\r\n]{1,256})';[ \t]*\r?$", re.MULTILINE)
_PREFIX = re.compile(r'^[ \t]*if \((quick|auto)save\) str = "\(([^"\r\n]{1,256})\) ?"\+ str;', re.MULTILINE)
_DRAW = re.compile(r'^[ \t]*drawText\(\d{3}, \d{2}, "\(([^"\r\n]{1,256})\)", 0xff0000\);[ \t]*\r?$',
                   re.MULTILINE)
_TEMPLATES = {
    '0166a6c1add4e60db1889b84a70e90cd70444796b37f0e4d58b72186a928c224': 'scenario/config.ks',
    '0edcfa41357c1603d7a4cb7bd20680afa4cb7e05759a4086a0e4874299c58143': 'scenario/saveload.ks',
    '430322062805ad4223413c8134b9a5c3f4d210f8436b2906ad7a842936feb223': 'scenario/saveload.ks',
    '4695e003ff908ed5b44232f063a526dc8aa8e84c52986b371e4ab252634190d0': 'scenario/saveload.ks',
    '488dad4d26583d1d7084e18404c0006ebc32b13242948bc27d9b95fe0f887480': 'scenario/saveload.ks',
    '5a7bfd3216dcd898d966373863631561b043fefd175ad0460de042a5c1228867': 'scenario/saveload.ks',
    '614948343e1c52841d3b2e5ff8d53fc3705510817e5f432bfcb860afc3fdcc3b': 'scenario/saveload.ks',
    '6d16782beefb16e2a5f9ac9b999322b9c525b98928d16fee8d9930be86c56e08': 'scenario/config.ks',
    '6d250f8b77be87a138108349df4aaa64b82b3a818d48880e68135e54c69cf7c5': 'scenario/config.ks',
    '808bc8e2cc1765faf40a0852ca278e238b590007f9610353a71fc0848f3af744': 'scenario/saveload.ks',
    '99efc6b3e7292b6dd1666dfc9be6b0b3a065aa46c5a402e215301b6cb3500449': 'scenario/saveload.ks',
    'c41353e7fafc6aab7ab5a440e1a0529811024a8b8dde9f07819457bbf8b7d012': 'scenario/saveload.ks',
    'd6ce45e6ce0ab02a4df5d2114ff54f6fb66074e433130194f632df949b2ae7a4': 'scenario/config.ks',
    'd730c05651d31ca9d273c68a3aa40804236e29476b0305dcbfad8a31dd991fcc': 'scenario/saveload.ks',
    'f74c52ea36c59e850b051d4f770a87029f0644f3a4fd2f056586008506a42a7a': 'scenario/config.ks',
}


def literal(value):
    """Exclude escapes, control words, quoted-string boundaries and embedded KAG."""
    return (0 < len(value) <= 256 and value == value.strip()
            and any(c.isalnum() for c in value) and value.isprintable()
            and not any(c in value for c in '"\x60\\[]%&$@{}'))


def _status(text):
    seen = []
    for hit in _EMPTY.finditer(text):
        seen.append(('question-slot-empty', *hit.span(1)))
    for hit in _PREFIX.finditer(text):
        seen.append((f'question-slot-{hit[1]}', *hit.span(2)))
    for i, hit in enumerate(_DRAW.finditer(text), 1):
        seen.append((f'question-slot-marker-{i}', *hit.span(1)))
    return seen


def _fields(text):
    if 'askYesNo(' not in text or len(text) > 65536 or '\0' in text:
        return None
    if 'var prompt =' in text:
        rows = list(_SAVE.finditer(text))
        if [m[1] for m in rows] != ['var prompt =', 'prompt +='] * 2:
            return None
        name = 'scenario/saveload.ks'
        spans = _status(text)
        for i, hit in enumerate(rows):
            start, end = hit.span(2)
            if i % 2 == 0:
                if not hit[2].endswith(' '):
                    return None
                spans.append((f'question-delete-{i // 2 + 1}-before-slot', start, end - 1))
            elif hit[2] != '?':
                offset = 2 if hit[2].startswith(': ') else int(hit[2].startswith(' '))
                spans.append((f'question-delete-{i // 2 + 1}-after-slot', start + offset, end))
    else:
        matches = list(_CONFIG.finditer(text))
        if len(matches) != 1:
            return None
        name = 'scenario/config.ks'
        hit = matches[0]
        start, end = hit.span(1)
        sep = hit[1].find(r'\n\n')
        if sep == -1:
            spans = [('question-return-title', start, end)]
        else:
            spans = [('question-return-title', start, start + sep),
                     ('question-unsaved-progress', start + sep + 4, end)]
    parts, last = [], 0
    for field, start, end in spans:
        if start < last or not literal(text[start:end]) or (field == 'question-slot-empty' and "'" in text[start:end]):
            return None
        parts.extend((text[last:start], '\0'))
        last = end
    parts.append(text[last:])
    return name, tuple(spans), sha256(''.join(parts).encode('utf-8')).hexdigest()


def match(text):
    fields = _fields(text)
    if fields and _TEMPLATES.get(fields[2]) == fields[0]:
        return fields[:2]
    return None
