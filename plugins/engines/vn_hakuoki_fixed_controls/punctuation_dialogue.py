# SPDX-License-Identifier: GPL-3.0-only
"""English story punctuation on the reviewed Kyoto and Edo source scripts."""
from dataclasses import replace
from hashlib import sha256
import re
from struct import pack_into

from scriptneko.sdk import Document, Unit

from .dialogue import CONTROL, segments
from .edo_audio_collision_label import EdoAudioCollisionLabel
from .edo_display_labels import BASE, qualified_records
from .kyoto_singleton_roster import KyotoSingletonRosterLabels
from .kyoto_source_labels import CONFIG as KYOTO_CONFIG
from .native_stcm import INS, MAX_BYTES, fail, instructions, literal_argument, native_literal
from .punctuation_admission import ADMITTED


FORMAT = "vn_hakuoki_fixed_controls:exact-english-story-punctuation"
GRAMMAR = re.compile(r"[.?!]{1,16}")
EDO_CONFIG = {"variant": "edo-steam-en-adjacent-display-labels-v1", "speaker_scope": "ordinary_dialogue"}


def key_for(message, ordinal):
    return f"line-{message:07d}-{ordinal}"


def sha(raw):
    return sha256(raw).hexdigest()


class EnglishStoryPunctuation:
    api_version = 1
    version = "1.0.0"
    admission = ADMITTED
    replacement_error = "Expected one to sixteen periods, question marks, or exclamation marks"
    format_id = FORMAT

    def __init__(self):
        self.adapters = {
            "kyoto": (KyotoSingletonRosterLabels(), KYOTO_CONFIG),
            "edo": (EdoAudioCollisionLabel(qualified_records()), EDO_CONFIG),
        }

    def validate_config(self, config):
        if set(config) != {"edition"} or config["edition"] not in self.adapters:
            fail("config", "Select an exact English Hakuoki story recipe")

    def _qualified_source(self, raw, edition):
        adapter, _ = self.adapters[edition]
        qualified = self.admission[edition]
        if (pin := sha(raw)) in qualified:
            return raw, qualified[pin]
        for pin, size, references in adapter.source_records.get(sha(raw[:112]), ()):
            if pin not in qualified or len(raw) <= size:
                continue
            spans = qualified[pin]
            restored = bytearray(raw[:size])
            for offset, pointer in references:
                pack_into("<I", restored, offset, pointer)
            for message, _, pointer in spans:
                pack_into("<I", restored, message + INS.size, pointer)
            original = bytes(restored)
            if sha(original) == pin:
                return original, spans
        fail("edition", "Script is outside the exact English story punctuation scope")

    def valid_fragment(self, value):
        return GRAMMAR.fullmatch(value) is not None

    def valid_replacement(self, source, value):
        return self.valid_fragment(value)

    def _slots(self, raw, admitted):
        rows = {row.offset: row for row in instructions(raw)}
        slots = {}
        for message, ordinal, _ in admitted:
            text = literal_argument(raw, rows[message])
            parts = list(segments(text)) if text is not None else []
            if not 0 <= ordinal < len(parts):
                fail("literal", "Expected an exact projected punctuation segment")
            start, end = parts[ordinal]
            segment = text[start:end]
            value = segment.strip()
            if not self.valid_fragment(value):
                fail("literal", "Expected one to sixteen periods, question marks, or exclamation marks")
            slots[key_for(message, ordinal)] = (message, start + len(segment) - len(segment.lstrip()),
                                                start + len(segment.rstrip()), value)
        return slots

    def _write(self, original, original_doc, adapter, config, admitted, ordinary, punctuation):
        base = adapter.render(original_doc, ordinary, config) if ordinary else original
        if not punctuation:
            return base, base
        slots = self._slots(base, admitted)
        grouped = {}
        for key, target in punctuation.items():
            message, start, end, source = slots[key]
            if not self.valid_replacement(source, target):
                fail("literal", self.replacement_error)
            grouped.setdefault(message, []).append((start, end, target))
        out = bytearray(base)
        for row in instructions(base):
            if row.offset not in grouped:
                continue
            text = literal_argument(base, row)
            controls = CONTROL.findall(text)
            for start, end, value in sorted(grouped[row.offset], reverse=True):
                text = text[:start] + value + text[end:]
            if CONTROL.findall(text) != controls:
                fail("control", "Native message controls changed")
            pack_into("<I", out, row.offset + INS.size, len(out))
            out.extend(native_literal(text))
            if len(out) > MAX_BYTES:
                fail("limit", "Replacement exceeds the qualified script budget")
        return bytes(out), base

    def parse(self, raw, config):
        self.validate_config(config)
        edition = config["edition"]
        adapter, base_config = self.adapters[edition]
        original, admitted = self._qualified_source(raw, edition)
        baseline = adapter.parse(original, base_config)
        slots = self._slots(original, admitted)
        current = slots
        ordinary = baseline
        if original != raw:
            current = self._slots(raw, admitted)
            edited = adapter.base.parse(raw, BASE)
            if [unit.key for unit in baseline.units] != [unit.key for unit in edited.units]:
                fail("projection", "Native source changed the set of regular dialogue units")
            prose = {old.key: new.source for old, new in zip(baseline.units, edited.units, strict=True)
                     if old.source != new.source}
            marks = {key: value[3] for key, value in current.items() if slots[key][3] != value[3]}
            rebuilt, base = self._write(original, baseline, adapter, base_config, admitted, prose, marks)
            if rebuilt != raw:
                fail("edition", "Script contains bytes outside the qualified native projection")
            if prose:
                ordinary = adapter.parse(base, base_config)
        units = [*ordinary.units, *(Unit(key, span[3]) for key, span in current.items())]
        units.sort(key=lambda unit: tuple(map(int, unit.key.split("-")[1:])))
        return Document(self.format_id, raw, tuple(replace(unit, order=i) for i, unit in enumerate(units)), None)

    def render(self, document, translations, config):
        if self.parse(document.raw, config) != document:
            fail("snapshot", "Punctuation document differs from its canonical projection")
        requested = {unit.key: unit.source for unit in document.units}
        for key, value in translations.items():
            if key not in requested or not isinstance(value, str):
                fail("literal", "Unknown target in the exact story")
            requested[key] = value
        edition = config["edition"]
        adapter, base_config = self.adapters[edition]
        original, admitted = self._qualified_source(document.raw, edition)
        baseline = adapter.parse(original, base_config)
        slots = self._slots(original, admitted)
        prose = {unit.key: requested[unit.key] for unit in baseline.units if requested[unit.key] != unit.source}
        marks = {key: requested[key] for key, slot in slots.items() if requested[key] != slot[3]}
        rebuilt, _ = self._write(original, baseline, adapter, base_config, admitted, prose, marks)
        return rebuilt
