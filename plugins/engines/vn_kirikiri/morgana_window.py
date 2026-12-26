# SPDX-License-Identifier: GPL-3.0-only
"""Pinned MainWindow prompts. Only literal spans change, never TJS expressions."""
from hashlib import sha256
import re
import unicodedata


PATH = 'system/MainWindow.tjs'
_TEMPLATES = frozenset({
    '18ff3c7daf9c9bf987753d6b005fa466c4b9c7030b84ef4a793fc3dca2bf33fc',
    '3eda851d30374a3ee5122635efb43b163a94c74004c56f2355e2253f3190217a',
    '5f4aad52959641f91761c853a064874e4ea9e96bbac9a32f5954ad381a1dc05b',
    '70e85c5e8c6dbb0c7797d604d619b043caff4f437ab054f62a87020f3d6307fb',
    '7d525a9100e6acfff90701769d1a84907b415ba13475b187090d558b2e6efda3',
    '832d8cf53fbb18b8d4842a453cd5c90a299be0906e47626c5d15d2286a62f32f',
    'ab2db5481a608e5cc43169060cc770c90484dabd95d4999c629ab3712717153d',
    'bffd7625d50cb8a71be9130670539e9e3f1676d5ac8d00c9e90bdea267b9ddd2',
    'ccd2f2e491bc98ed9e414093bb5672eb69558bed6c1891e4a3422a4435576f6d',
    'ea2a444e99c0bffd59e3fc731921ea192507bcc31d51b0c128948d5ed00a3cfb',
    'feb52e8512fd121f561adc5d5c8e95df2ed17c5585ba9d8810b0d4303d207fec',
})
_QUOTED = re.compile(r'"([^"\r\n]*)"')
_AUTO = re.compile(r'result = kag\.(save|load)BookMarkWithAsk\(num,true,"[^"]+"\+autonum\);')


def literal(value):
    return (type(value) is str and 0 < len(value) <= 160 and value == value.strip()
            and any(c.isalnum() for c in value) and value.isprintable()
            and all(c in " .,:!?()-–—…。、！？：，（）'’" or unicodedata.category(c)[0] in 'LMN'
                    for c in value))


def _fields(text):
    """Fixed line bands from 13 checked scripts, gated by the full mask below."""
    side = ''
    auto = set()
    offset = 0
    for line, row in enumerate(text.split('\n'), 1):
        start = offset
        offset += len(row) + 1
        if not (550 <= line <= 590 or 2100 <= line <= 2260 or 2330 <= line <= 2440
                or 5960 <= line <= 6150):
            continue
        stripped = row.strip()
        if stripped.startswith('function saveBookMarkWithAsk('):
            side = 'save'
        elif stripped.startswith('function loadBookMarkWithAsk('):
            side = 'load'
        if stripped == 'prompt += autostr;':
            auto.add(side)
        if stripped.startswith('super.onCloseQuery(askYesNo("'):
            kind = 'exit'
        elif stripped.startswith('var result = askYesNo("'):
            kind = 'title'
        elif side and stripped.startswith(('var prompt = "', 'prompt = "', 'prompt += "')):
            # The Korean load declaration is overwritten in both branches.
            if line == 2241 and stripped.startswith('var prompt = "'):
                continue
            kind = side
        elif (hit := _AUTO.fullmatch(stripped)) and hit[1] in auto:
            kind = hit[1] + '-auto'
        else:
            continue
        index = 0
        for quoted in _QUOTED.finditer(row):
            pos = start + quoted.start(1)
            for part in quoted[1].split(r'\n\n'):
                frame = ' “”:「」'
                left = pos + len(part) - len(part.lstrip(frame))
                right = pos + len(part.rstrip(frame))
                pos += len(part) + 4
                if any(c.isalnum() for c in text[left:right]):
                    index += 1
                    yield f'window-{kind}-{line}-{index}', left, right


def match(text):
    if len(text) > 256000 or '\0' in text or 'function saveBookMarkWithAsk(' not in text:
        return None
    parts, spans, pos = [], [], 0
    for key, start, end in _fields(text):
        if len(spans) >= 24 or start < pos or not literal(text[start:end]):
            return None
        parts.extend((text[pos:start], '\0'))
        spans.append((key, start, end))
        pos = end
    parts.append(text[pos:])
    if spans and sha256(''.join(parts).encode('utf-8')).hexdigest() in _TEMPLATES:
        return tuple(spans)
    return None
