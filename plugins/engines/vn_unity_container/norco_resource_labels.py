# SPDX-License-Identifier: GPL-3.0-only
"""Conservative lexical editing of the stock NORCO English Resources tables."""
from collections import Counter
from dataclasses import dataclass
import re

from .simple_textasset import decode, encode
from scriptneko.sdk import FormatError


ROW = re.compile(r'[ \t]*(?P<key>[^\r\n]+?)[ \t]*::[ \t]*"(?P<value>[^\r\n]*)"[ \t]*')
SPECIAL = frozenset('{}<>%#[]\\|$@`"')


@dataclass(frozen=True)
class Label:
    key: str
    value: str
    start: int
    end: int


def labels(text):
    result, cursor = [], 0
    for line in text.split('\r\n'):
        if line.strip():
            match = ROW.fullmatch(line)
            if match is None or len([part for part in line.split('::') if part]) != 2:
                raise FormatError('native_fields', 'Unknown NORCO localization row syntax')
            begin, end = match.span('value')
            result.append(Label(match['key'], match['value'], cursor + begin, cursor + end))
        elif '\n' in line or '\r' in line:
            raise FormatError('native_fields', 'Unknown NORCO localization newline syntax')
        cursor += len(line) + 2
    return tuple(result)


def is_plain(value):
    return (
        bool(value.strip())
        and not (set(value) & SPECIAL)
        and '::' not in value
        and all(char.isprintable() for char in value)
    )


def admissible(row, key_counts):
    return key_counts[row.key] == 1 and is_plain(row.value) and any(char.isalpha() for char in row.value)


def editable_occurrences(raw_tables):
    key_counts = Counter(row.key for raw in raw_tables.values() for row in labels(decode(raw).text))
    return {
        path_id: {row.key for row in labels(decode(raw).text) if admissible(row, key_counts)}
        for path_id, raw in raw_tables.items()
    }, key_counts


def replace_values(raw, edits, admitted):
    native = decode(raw)
    if set(edits) - admitted:
        raise FormatError('unknown_unit', 'NORCO value is controlled, duplicated, or outside the admitted table')
    rows = [row for row in labels(native.text) if row.key in edits]
    if {row.key for row in rows} != edits.keys() or len(rows) != len(edits):
        raise FormatError('snapshot', 'NORCO values no longer match their exact native table')
    rebuilt = native.text
    for row in reversed(rows):
        value = edits[row.key]
        if (
            type(value) is not str
            or not is_plain(value)
            or not any(char.isalpha() for char in value)
            or len(value.encode('utf-8')) > 4096
            or value.strip() != value
        ):
            raise FormatError('native_fields', 'NORCO expects a bounded plain value without surrounding whitespace')
        # Keep any authored padding inside the outer quotes as well.
        previous = row.value
        leading = len(previous) - len(previous.lstrip())
        trailing = len(previous.rstrip())
        lexical = previous[:leading] + value + previous[trailing:]
        rebuilt = rebuilt[:row.start] + lexical + rebuilt[row.end:]
    fresh = labels(rebuilt)
    previous = labels(native.text)
    if tuple(row.key for row in fresh) != tuple(row.key for row in previous) or any(
        after.value.strip() != edits.get(before.key, before.value.strip())
        for before, after in zip(previous, fresh, strict=True)
    ):
        raise FormatError('native_fields', 'Rebuilt NORCO localization values did not round-trip')
    return encode(native, rebuilt)
