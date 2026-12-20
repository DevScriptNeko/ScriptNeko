# SPDX-License-Identifier: GPL-3.0-only
"""Keep the exact two pre-qualified private-use glyphs in native choice labels."""

from collections.abc import Mapping
from dataclasses import dataclass
from struct import pack_into

from scriptneko.sdk import Document, Unit

from . import dsc
from .archive import _canonical_equal
from .literal_runs import GLYPHS, Run, runs
from .scenario import MAX_BYTES, MAX_TEXT, MAX_TRANSLATION_CHARACTERS, _literal, fail
from .making_choice import MakingChoiceCodec, SPACE, choice_sites


@dataclass(frozen=True)
class GlyphChoice:
    offset: int
    original: bytes
    spans: tuple[Run, ...]


@dataclass(frozen=True)
class GlyphChoices:
    prior: Document
    labels: tuple[GlyphChoice, ...]


class MakingChoiceGlyphCodec:
    api_version, version = 1, '1.0.0'
    format_id = 'vn_bgi:scenario1-making-glyph-selectex'

    def __init__(self, cancellation=None):
        self.plain = MakingChoiceCodec(cancellation)
        self.cancellation = cancellation

    def validate_config(self, config):
        self.plain.validate_config(config)

    def parse(self, raw, config):
        previous = self.plain.parse(raw, config)
        state = previous.state.prior.state.inner.state
        units = list(previous.units)
        labels = []
        for call, problem, native_labels in choice_sites(state.script, self.cancellation):
            if problem:
                continue
            for ordinal, (offset, _, content, text, editable) in enumerate(native_labels, 1):
                if (editable or not text or not any(char in GLYPHS for char in text)
                        or not _literal(''.join(char for char in text if char not in GLYPHS))):
                    continue
                parts = []
                for number, (span, plain) in enumerate(runs(text, content, call), 1):
                    key = f'choice-{call:08x}-{ordinal:02d}-part-{number:02d}'
                    parts.append(Run(key, span.start, span.stop))
                    units.append(Unit(key, plain, order=len(units)))
                if parts:
                    labels.append(GlyphChoice(state.code_base + offset + 4, content, tuple(parts)))
        return Document(self.format_id, raw, tuple(units), GlyphChoices(previous, tuple(labels)))

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail('snapshot', 'Supply the original native choice document and target mapping')
        checked = self.parse(document.raw, config)
        if not _canonical_equal(document, checked):
            fail('snapshot', 'Native glyph-choice snapshot changed')
        keys = {value.key: value.source for value in checked.units}
        regular = {value.key for value in checked.state.prior.units}
        frozen, size = {}, 0
        for key, value in translations.items():
            if type(key) is not str or key not in keys or key in frozen:
                fail('unknown_key', 'Native glyph-choice target is absent or duplicated')
            if type(value) is not str or not value or len(value) > MAX_TEXT or value != value.strip(SPACE) or not _literal(value):
                fail('text', 'A target cannot supply native separators, controls or markup')
            size += len(value)
            if size > MAX_TRANSLATION_CHARACTERS:
                fail('limit', 'Native glyph-choice target character budget exceeded')
            try:
                value.encode('cp932', errors='strict')
            except UnicodeError as error:
                fail('encoding', 'Native glyph-choice targets require CP932')
            if keys[key] != value:
                frozen[key] = value
        if not _canonical_equal(document, checked):
            fail('snapshot', 'Native glyph-choice snapshot changed during callbacks')
        existing = checked.state.prior
        merged = self.plain.render(existing, {k: v for k, v in frozen.items() if k in regular}, config)
        changed = [label for label in checked.state.labels if any(span.key in frozen for span in label.spans)]
        if changed:
            state = self.plain.parse(merged, config).state.prior.state.inner.state
            script = bytearray(state.script)
            for label in changed:
                sections, index = [], 0
                for span in label.spans:
                    sections.append(label.original[index:span.start])
                    sections.append(frozen[span.key].encode('cp932') if span.key in frozen else label.original[span.start:span.stop])
                    index = span.stop
                parts = b''.join((*sections, label.original[index:], b'\0'))
                if len(script) + len(parts) > MAX_BYTES:
                    fail('limit', 'Native glyph-choice update exceeds the script budget')
                pack_into('<i', script, label.offset, len(script) - state.code_base)
                script.extend(parts)
            merged = dsc.encode(state.envelope, bytes(script), self.cancellation) if config['envelope'] == 'dsc1' else bytes(script)
        reopened = self.parse(merged, config)
        desired = [(value.key, frozen.get(value.key, value.source), value.speaker) for value in checked.units]
        if [(value.key, value.source, value.speaker) for value in reopened.units] != desired:
            fail('structure', 'Native glyph-choice output changed a separator or speaker identity')
        return merged
