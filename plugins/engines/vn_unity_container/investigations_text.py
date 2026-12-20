# SPDX-License-Identifier: GPL-3.0-only
"""Native structural helpers and unregistered partial message research.

The legacy spans() walk below is not a qualified dialogue format: its empirical
table truncates GK1 records and misstates GK2 E2B0. Complete record parsing uses
investigations_qualified_text and its pinned Collection-specific width facts.
"""

from dataclasses import dataclass
from struct import Struct

from scriptneko.sdk import FormatError


U16 = Struct('<H')
U32 = Struct('<I')
GK1_ENTRY = Struct('<4I')
SPT_HEAD = Struct('<4HIH')
SPT_ENTRY = Struct('<IIH')
SPT_MASK = 0x55AA
GK1_CONTROL = 0xFFFFFF
# Earlier incomplete research subset; not a registered production format.
GK1_ARITY = {2: 1, 3: 1, 4: 1, 5: 1, 7: 1, 8: 2, 9: 2, 10: 1,
             11: 1, 14: 4, 15: 9, 16: 3, 21: 1, 22: 1, 23: 4, 24: 3,
             25: 1, 29: 1, 33: 2, 34: 2, 37: 3, 38: 1, 41: 1}
# Earlier empirical SPT counts; not authority for the qualified parser.
SPT_ARITY_GROUPS = (
    '040 041 042 043 102 104 106 10e 11e 121 126 127 129 12b 143 149 14f 154 166 171 17b 17c 17d 181 186 18f 191 194 197 19a 19b 19c 19e 1a7 1a9 1ae 1ba 1bb 1c3 1cd 1cf 1d1 1d2 1d3 1d5 1d9 1da 1db 1de 1e3 1e7 1eb 1ef 1f0 1f7 1f8 1fc 1fe 1ff 202 203 204 206 209 20d 20f 210 213 21c 221 225 226 227 228 229 22a 22c 230 231 232 233 23d 240 241 246 24e 252 25a 25b 280 281 282 283 284 285 901',
    '080 081 100 107 108 112 115 11a 11c 124 12a 131 132 134 13e 144 14b 14d 158 159 15a 160 162 169 16a 16d 16e 173 180 183 184 185 195 196 199 19d 1a0 1a2 1ab 1ac 1af 1b9 1c0 1c1 1c6 1cc 1ce 1e6 1e9 1f1 1f2 1f3 1f4 1f9 1fb 201 205 20b 20c 20e 211 215 217 21d 21e 21f 220 224 22b 22e 235 236 23f 244 245 24c 24d 250 251 264 265 267',
    '101 10f 110 116 118 119 11b 11d 120 125 128 12c 12d 12f 137 146 148 14e 150 153 15c 15f 161 163 164 165 168 16b 172 174 176 177 178 179 17f 182 187 188 189 18b 18d 192 193 198 19f 1a1 1a3 1a8 1b0 1b2 1b7 1b8 1bc 1d0 1dd 1df 1e4 1e8 1ea 1ec 1ed 1ee 214 22d 23e 242 24b 24f 256 257 261 262 263 2b0',
    '10d 113 122 135 145 14a 14c 151 152 155 157 15b 15d 16c 175 17a 1a5 1aa 1bd 1be 1c9 1cb 1e2 1e5 222 243 268 2a0',
    '091 117 123 12e 141 142 156 15e 167 16f 17e 1b3 1dc 1fa 1fd 200 208 20a 216 254 260 269',
    '114 11f 1a6 218 255',
    '111 13a 13b 13c 13d 219',
    '133 13f 140 21a',
    '0b0 1ad 21b',
)
SPT_ARITY = {0xE000 + int(code, 16): argc for argc, group in enumerate(SPT_ARITY_GROUPS)
             for code in group.split()}


@dataclass(frozen=True)
class Row:
    start: int
    end: int
    bound: int
    index: int


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    text: str
    speaker_id: int | None


def records(raw, game):
    if type(raw) is not bytes or not 4 <= len(raw) <= 8 * 1024**2:
        return None
    if game == 'gk1':
        if len(raw) < U32.size or len(raw) % U32.size:
            return None
        count, = U32.unpack_from(raw)
        start = U32.size + count * GK1_ENTRY.size
        if not count or start > len(raw):
            return None
        rows = []
        for i, (_, _, _, length) in enumerate(GK1_ENTRY.iter_unpack(raw[U32.size:start])):
            end = start + length * U32.size
            if end > len(raw):
                return None
            rows.append(Row(start, end, end, U32.size + i * GK1_ENTRY.size + 12))
            start = end
        return tuple(rows) if start == len(raw) else None
    if game != 'gk2' or len(raw) < 22 or raw[:4] != b' TPS':
        return None
    version, count, _, mask, start, length = SPT_HEAD.unpack_from(raw, 4)
    table_end = 18 + (count - 1) * SPT_ENTRY.size
    if version != 0x0100 or mask != SPT_MASK or not count or start != table_end + 4 or start > len(raw):
        return None
    entries = [(start, length, 12)]
    entries.extend((off, n, 22 + i * SPT_ENTRY.size)
                   for i, (_, off, n) in enumerate(SPT_ENTRY.iter_unpack(raw[18:table_end])))
    bounds = [off for off, _, _ in entries[1:]] + [len(raw)]
    rows = []
    for (off, length, index), bound in zip(entries, bounds, strict=True):
        end = off + U16.size * length
        if off % 2 or bound % 2 or not start <= off <= end <= bound <= len(raw):
            return None
        rows.append(Row(off, end, bound, index))
    return tuple(rows)


def literal(word):
    return word == 10 or 32 <= word <= 0x10FFFF and not (
        127 <= word < 160 or 0xD800 <= word <= 0xF8FF or word in (0xFFFE, 0xFFFF))


def row_words(raw, row, game):
    if game == 'gk1':
        return tuple(word for word, in U32.iter_unpack(raw[row.start:row.end]))
    return tuple(word ^ SPT_MASK for word, in U16.iter_unpack(raw[row.start:row.end]))


def spans(words, game):
    start = index = 0
    speaker_id = None
    width = U32.size if game == 'gk1' else U16.size
    while index <= len(words):
        word = words[index] if index < len(words) else -1
        if game == 'gk2' and 0xE000 <= word <= 0xF8FF or not literal(word):
            if index > start:
                text = ''.join(map(chr, words[start:index]))
                if any(char.isalpha() for char in text):
                    yield Span(width * start, width * index, text, speaker_id)
            if index == len(words):
                return
            if game == 'gk1':
                if word != GK1_CONTROL or index + 1 >= len(words):
                    return
                arity = GK1_ARITY.get(words[index + 1])
                if arity is None or index + 2 + arity > len(words):
                    return
                index += 2 + arity
            else:
                arity = SPT_ARITY.get(word)
                if arity is None or index + 1 + arity > len(words):
                    return
                if word == 0xE101:
                    speaker_id = words[index + 2]
                elif word in (0xE100, 0xE102, 0xE104):
                    speaker_id = None
                index += 1 + arity
            start = index
        else:
            index += 1


def encode(text, game):
    if (type(text) is not str or not text.strip() or not any(char.isalpha() for char in text)
            or any(not literal(ord(char)) for char in text) or len(text) > 65535):
        raise FormatError('controls', 'A replacement must contain text and preserve native command boundaries')
    if game == 'gk1':
        return b''.join(U32.pack(ord(char)) for char in text)
    if any(ord(char) > 0xFFFF for char in text):
        raise FormatError('encoding', 'The selected SPT profile requires one 16-bit word per character')
    return b''.join(U16.pack(ord(char) ^ SPT_MASK) for char in text)


def rewrite(raw, game, rows, edits):
    if not edits:
        return raw
    header = bytearray(raw[:rows[0].start])
    result = bytearray()
    for i, row in enumerate(rows):
        offset = len(header) + len(result)
        previous = 0
        for span, value in edits.get(i, ()):
            result.extend(raw[row.start + previous:row.start + span.start])
            result.extend(encode(value, game))
            previous = span.end
        result.extend(raw[row.start + previous:row.end])
        length = len(header) + len(result) - offset
        if game == 'gk1':
            U32.pack_into(header, row.index, length // U32.size)
        else:
            if length // U16.size > 65535:
                raise FormatError('limit', 'The translated SPT record exceeds its native 16-bit length')
            U32.pack_into(header, row.index, offset)
            U16.pack_into(header, row.index + U32.size, length // U16.size)
        result.extend(raw[row.end:row.bound])
    return bytes(header + result)
