# SPDX-License-Identifier: GPL-3.0-only
"""Own ScriptNeko CSV wire grammar reused without an engine dependency."""
from dataclasses import dataclass
from scriptneko.sdk import FormatError

def fail(code, message):
    raise FormatError(code, message)

@dataclass(frozen=True)
class Cell:
    start: int
    end: int
    value: str
    quoted: bool


def rows(text):
    position, row_number, fields = 0, 0, []
    while position < len(text):
        start, quoted = position, text[position] == '"'
        if quoted:
            position += 1
            pieces, segment = [], position
            while True:
                end = text.find('"', position)
                if end < 0:
                    fail("csv", "Unterminated quoted CSV field")
                pieces.append(text[segment:end])
                if end + 1 < len(text) and text[end+1] == '"':
                    pieces.append('"')
                    position = segment = end + 2
                    continue
                position = end + 1
                break
            value = "".join(pieces)
            if position < len(text) and text[position] not in ",\r\n":
                fail("csv", "Unknown CSV bytes after quoted field")
        else:
            while position < len(text) and text[position] not in ",\r\n":
                if text[position] == '"':
                    fail("csv", "CSV quotes require a complete quoted field")
                position += 1
            value = text[start:position]
        if len(value) > 1000000:
            fail("limit", "CSV field exceeds the literal size limit")
        fields.append(Cell(start, position, value, quoted))
        if len(fields) > 64:
            fail("limit", "CSV row exceeds64 columns")
        if position == len(text):
            row_number += 1
            yield row_number, tuple(fields)
            return
        delimiter = text[position]
        position += 1
        if delimiter == ",":
            if position == len(text):
                fields.append(Cell(position, position, "", False))
                row_number += 1
                yield row_number, tuple(fields)
            continue
        if delimiter == "\r":
            if position >= len(text) or text[position] != "\n":
                fail("csv", "Unquoted lone-CR CSV line endings are unsupported")
            position += 1
        row_number += 1
        if row_number > 100000:
            fail("limit", "CSV exceeds100000 data rows")
        yield row_number, tuple(fields)
        fields = []

