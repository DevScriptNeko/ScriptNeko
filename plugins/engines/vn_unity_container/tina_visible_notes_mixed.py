# SPDX-License-Identifier: GPL-3.0-only
"""Cumulative notebook format for the detached Christmas Tina recipe."""

from bisect import bisect_right
from dataclasses import replace

from scriptneko.sdk import Document, Unit

from .simple_textasset import decode
from .tina_ui import TinaUiFormat, fail, rows
from .tina_ui_package import TinaRgbaUiPhysical, text_config
from .tina_visible_notes import NOTES, PREFIX, TOKEN_BODY, digest


FORMAT = "vn_unity_container:tina-notebook-complete"
CONFIG = {"variant": "tina-unity2017-en-notebook-visible-v1"}
MEMBER = "class-49/path-p240.textasset"


def qualified_rows(raw):
    normalized, shifts = [], []
    previous_end = 0
    for label, _, _, stock in NOTES:
        anchor = f'msgctxt "CONFIGSETTING.NOTE.NOTETEXT.{label}"\r\n'.encode("ascii")
        start = raw.find(anchor, previous_end)
        if start < 0:
            fail("edition", "A qualified notebook record is missing")
        start += len(anchor)
        needle = TOKEN_BODY.match(raw, start)
        if needle is None:
            fail("edition", "A qualified notebook value is missing")
        if digest(needle.group()) != stock:
            # The normal parser handles edited values. It still rejects any unqualified malformed input.
            continue
        malformed = tuple(
            offset for offset in range(start, needle.end())
            if raw.startswith(b"\xe3\x80\x82", offset) and
            (offset + 3 == needle.end() or raw.startswith(b"\r\n", offset + 3))
        )
        if len(malformed) != 1:
            fail("edition", "Unexpected notebook continuation ending")
        cut, = malformed
        normalized.extend((raw[previous_end:cut], b'"'))
        shifts.append(cut + 1 - len(shifts) * 2)
        previous_end = cut + 3
    normalized.append(raw[previous_end:])

    def restore(offset):
        return offset + 2 * bisect_right(shifts, offset)

    found = rows(b"".join(normalized))
    expected = {f"entry-{ordinal:06d}": breaks for _, ordinal, breaks, _ in NOTES}
    complete = {row.key: row.value for row in found}
    if len(complete) != 104 or any(
        key not in complete or complete[key].count("\n") != breaks for key, breaks in expected.items()
    ):
        fail("edition", "Tina notebook context or line-break count changed")
    return tuple(replace(row, start=restore(row.start), end=restore(row.end)) for row in found)


class TinaMixedNotes(TinaUiFormat):
    format_id = FORMAT

    @staticmethod
    def validate_config(config):
        if config != CONFIG:
            fail("config", "Select the cumulative English notebook format")

    def parse(self, raw, config):
        self.validate_config(config)
        if self.cancellation is not None:
            self.cancellation.check()
        native = decode(raw)
        if native.prefix != PREFIX or native.bom:
            fail("edition", "Unexpected notebook TextAsset")
        selected = qualified_rows(native.text.encode("utf8"))
        return Document(
            FORMAT, raw, tuple(Unit(row.key, row.value, order=i) for i, row in enumerate(selected)), selected
        )


class MixedUiFormat:
    """Keep normal UI validation for the six other resource slots."""

    def parse(self, raw, config):
        return (TinaMixedNotes() if config == CONFIG else TinaUiFormat()).parse(raw, config)

    def render(self, document, translations, config):
        return (TinaMixedNotes() if config == CONFIG else TinaUiFormat()).render(document, translations, config)


class TinaCompleteNotebookPhysical(TinaRgbaUiPhysical):
    codec_id = "vn_unity_container:tina-rgba-english-notebook-physical"
    text_format = MixedUiFormat

    @staticmethod
    def text_config(name):
        return CONFIG if name == MEMBER else text_config(name)
