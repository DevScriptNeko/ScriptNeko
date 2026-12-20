# SPDX-License-Identifier: GPL-3.0-only
"""Edit literal-only Making*Lovers choice-array labels by their verified pointers."""

from collections.abc import Mapping
from dataclasses import dataclass
from struct import pack_into

from scriptneko.sdk import Document, Unit

from . import dsc
from .archive import _canonical_equal
from .literal_runs import BgiLiteralRuns
from .scenario import BgiScenario, MAX_BYTES, MAX_TEXT, MAX_TRANSLATION_CHARACTERS, _literal, fail
from .strict_line_feed import BgiStrictLineFeedRuns
from .making_mixed_lf import MakingMixedLineFeed


SPACE = ' \u3000'


def operands(instructions):
    return tuple((op, args) for _, op, args in instructions)


def is_select_call(code, strings, i):
    return i > 0 and code[i][1] == 0x1c and code[i - 1][1] == 3 and strings[code[i - 1][2][0]][0] == b'_SelectEx'


def extract_choice_array(code, targets, i):
    """Only finite straight-line arrays with a proved count and cleanup become UI labels."""
    end = i - 2
    rows = []
    if end < 2 or operands(code[end:i + 1])[:1] != ((0, (0,)),):
        return (), 'unknown_call_mode'
    while end >= 9 and len(rows) < 32:
        view = code[end - 7:end]
        fields = operands(view)
        if (fields[:5] != ((0x10, ()), (0, (4,)), (0x20, ()), (0x11, ()), (2, (4,)))
                or fields[5][0] != 3 or fields[6] != (9, (2,))):
            break
        rows.append(view[5])
        end -= 7
    count = len(rows)
    if not rows or operands(code[end - 2:end]) != ((0, (count,)), (2, (0,))):
        return (), 'unknown_array_construction'
    if operands(code[i + 1:i + 5]) != ((0x10, ()), (0, (4 * count,)), (0x21, ()), (0x11, ())):
        return (), 'mismatched_stack_cleanup'
    if any(off in targets for off, _, _ in code[end - 1:i + 1]):
        return (), 'external_entry_into_array'
    return tuple(reversed(rows)), None


def choice_sites(raw, cancellation=None):
    _, _, code, strings, targets = BgiScenario(cancellation).layout(raw, allow_opaque_strings=True)
    for i, (call, _, _) in enumerate(code):
        if not is_select_call(code, strings, i):
            continue
        array, problem = extract_choice_array(code, targets, i)
        if problem is not None:
            yield call, problem, ()
            continue
        labels = []
        for offset, _, (address,) in array:
            content, decoded = strings[address]
            can_edit = bool(decoded and decoded.strip(SPACE) and decoded.encode('cp932') == content and _literal(decoded))
            labels.append((offset, address, content, decoded, can_edit))
        yield call, None, tuple(labels)


@dataclass(frozen=True)
class Choice:
    offset: int
    key: str
    left: bytes
    right: bytes


@dataclass(frozen=True)
class Snapshot:
    prior: Document
    choices: tuple[Choice, ...]


class MakingChoiceCodec:
    api_version = 1
    version = '1.0.0'
    format_id = 'vn_bgi:scenario1-making-selectex'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    @classmethod
    def validate_config(cls, config):
        if not isinstance(config, Mapping):
            fail('config', 'Select the reviewed Making*Lovers choice configuration')
        cls.base_codec(config).validate_config(config)

    @staticmethod
    def base_codec(config, cancellation=None):
        if 'terminal_angle_slots' in config or 'opaque_last_line_slots' in config:
            return MakingMixedLineFeed(cancellation)
        if 'line_feed_slots' in config:
            return BgiStrictLineFeedRuns(cancellation)
        return BgiLiteralRuns(cancellation)

    def parse(self, raw, config):
        self.validate_config(config)
        previous = self.base_codec(config, self.cancellation).parse(raw, config)
        state = previous.state.inner.state
        units, choices = list(previous.units), []
        for call, problem, labels in choice_sites(state.script, self.cancellation):
            if problem:
                continue
            for ordinal, (offset, _, _, text, editable) in enumerate(labels, 1):
                if not editable:
                    continue
                left = len(text) - len(text.lstrip(SPACE))
                right = len(text.rstrip(SPACE))
                key = f'choice-{call:08x}-{ordinal:02d}'
                units.append(Unit(key, text[left:right], order=len(units)))
                choices.append(Choice(state.code_base + offset + 4, key,
                                      text[:left].encode('cp932'), text[right:].encode('cp932')))
        return Document(self.format_id, raw, tuple(units), Snapshot(previous, tuple(choices)))

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail('snapshot', 'Making*Lovers choices require the original document and text mapping')
        checked = self.parse(document.raw, config)
        if not _canonical_equal(document, checked):
            fail('snapshot', 'Making*Lovers choice snapshot changed')
        previous = checked.state.prior
        prior_keys = {unit.key for unit in previous.units}
        known = {unit.key: unit.source for unit in checked.units}
        frozen, size = {}, 0
        for key, value in translations.items():
            if type(key) is not str or key not in known or key in frozen:
                fail('unknown_key', 'Making*Lovers choice target is absent or duplicated')
            if type(value) is not str or not value or len(value) > MAX_TEXT or value != value.strip(SPACE) or not _literal(value):
                fail('text', 'Making*Lovers choice and dialogue targets must be plain text')
            size += len(value)
            if size > MAX_TRANSLATION_CHARACTERS:
                fail('limit', 'Making*Lovers translation character budget exceeded')
            try:
                value.encode('cp932', errors='strict')
            except UnicodeError as error:
                fail('encoding', 'Making*Lovers choice and dialogue targets require CP932')
            if known[key] != value:
                frozen[key] = value
        if not _canonical_equal(document, checked):
            fail('snapshot', 'Making*Lovers snapshot changed during callbacks')
        if not frozen:
            return document.raw
        base = self.base_codec(config, self.cancellation)
        merged = base.render(previous, {key: value for key, value in frozen.items() if key in prior_keys}, config)
        changed_choices = [row for row in checked.state.choices if row.key in frozen]
        if changed_choices:
            state = base.parse(merged, config).state.inner.state
            script = bytearray(state.script)
            for row in changed_choices:
                value = row.left + frozen[row.key].encode('cp932') + row.right + b'\0'
                if len(script) + len(value) > MAX_BYTES:
                    fail('limit', 'Making*Lovers native choice exceeds the script budget')
                pack_into('<i', script, row.offset, len(script) - state.code_base)
                script.extend(value)
            merged = dsc.encode(state.envelope, bytes(script), self.cancellation) if config['envelope'] == 'dsc1' else bytes(script)
        reopened = self.parse(merged, config)
        expected = [(unit.key, frozen.get(unit.key, unit.source), unit.speaker) for unit in checked.units]
        if [(unit.key, unit.source, unit.speaker) for unit in reopened.units] != expected:
            fail('structure', 'Making*Lovers native choice changed occurrence or speaker identity')
        return merged
