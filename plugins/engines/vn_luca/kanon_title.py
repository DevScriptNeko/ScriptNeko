# SPDX-License-Identifier: GPL-3.0-only
"""Exact title member framing and immutable Japanese ruby annotations."""

import re

from scriptneko.sdk import Document, Unit

from .loopers_dialogue import U16, editable, fail, records
from .script import _Field, _read_string

TITLE_VARIANT = {"jp": 0, "en": 1, "cn": 2}
RUBY = re.compile(r"\$\[([^$\r\n]+)\$/([^$\r\n]+)\$\]")


def title_document(format_id, raw, native, locale):
    """Return None for any family other than the exact Kanon title table."""
    rows = records(native)
    if len(rows) != 102 or any(row.opcode != 29 for row in rows):
        return None
    units, fields = [], []
    for ordinal, row in enumerate(rows):
        if row.stop - row.params < 6:
            fail("variant", "Kanon title record is shorter than its native fields")
        identifier, = U16.unpack_from(native, row.params)
        if identifier != 201 + ordinal:
            fail("variant", "Kanon title IDs must be sequential locale triplets")
        end, (_, start, stop, encoding, text) = _read_string(
            native, row.params + 2, row.stop, "utf-16-le", locale,
        )
        if end != row.stop or not text or not editable(text, text):
            fail("variant", "Unexpected Kanon title literal or trailing data")
        if ordinal % 3 == TITLE_VARIANT[locale]:
            key = f"title-{identifier}"
            fields.append(_Field(key, start, stop, encoding, text))
            units.append(Unit(key, text, order=ordinal))
    return Document(format_id, raw, tuple(units), (rows, {}, tuple(fields)))


def ruby_editable(source, target):
    """Only alter prose outside complete, unchanged paired ruby spans."""
    if type(target) is not str:
        return False
    if "$/" not in source:
        return editable(source, target)
    original_spans = list(RUBY.finditer(source))
    target_spans = list(RUBY.finditer(target))
    if not original_spans or [m.group() for m in original_spans] != [m.group() for m in target_spans]:
        return False
    return all((not before and not after) or ("$/" not in before and editable(before, after))
               for before, after in zip(_outside(source, original_spans),
                                        _outside(target, target_spans), strict=True))


def _outside(value, spans):
    offset = 0
    for span in spans:
        yield value[offset:span.start()]
        offset = span.end()
    yield value[offset:]
