# SPDX-License-Identifier: GPL-3.0-only
"""English STORY helper operands under their own adjacent labels."""

from collections.abc import Mapping
from plugins.vn_hakuoki_fixed_controls.dialogue import CONTROL, segments
from plugins.vn_hakuoki_fixed_controls.native_stcm import (
    INS,
    MAX_BYTES,
    U32,
    fail,
    native_literal,
    text_value,
)
from plugins.vn_hakuoki_fixed_controls.protagonist_labels import (
    PROTAGONIST,
    NAME_OPERAND_SHA256,
)
from plugins.vn_hakuoki_fixed_controls.edo_numbered_labels import label_class
from .text import pin, text_at, BASE, CFG, key_for
from .reactions import EdoReactions
from .branch_sites import BINDINGS
import re
from scriptneko.sdk import Document, Unit


def visible_span(text):
    return text_value(text) or (
        isinstance(text, str) and re.fullmatch(r"[.,!?]+", text) is not None
    )


def scopes(value):
    result = []
    for ordinal, (start, end) in enumerate(segments(value)):
        text = value[start:end].strip()
        # A detached quotation mark is structural, not an editable translation.
        if not text_value(text):
            inner = text.strip("”")
            if not inner:
                continue
            if not re.fullmatch(r"(?:--)?[.,!?]{1,16}", inner):
                fail("punctuation", "Unsupported branch fragment")
            prefix = int(text.startswith("”")) + (2 if inner.startswith("--") else 0)
            start += len(value[start:end]) - len(value[start:end].lstrip()) + prefix
            text = inner.removeprefix("--")
            end = start + len(text)
        if visible_span(text):
            begin = start + len(value[start:end]) - len(value[start:end].lstrip())
            result.append((ordinal, begin, begin + len(text), text))
    return result


class EdoBranchRoles(EdoReactions):
    format_id = "vn_hakuoki_edo_inline_branches:branch-roles"

    def __init__(self):
        super().__init__(BINDINGS)

    def stock(self, raw):
        edition = self.baseline.admission["edo"]
        if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
            fail("limit", "Expected bounded Edo story bytes")
        digest = pin(raw)
        if digest in edition:
            return raw, self.bound.get(digest, ())
        qualified, _ = self.baseline.adapters["edo"]
        for digest, extent, refs in qualified.source_records.get(pin(raw[:112]), ()):
            if digest not in edition or not extent < len(raw):
                continue
            branch = self.bound.get(digest, ())
            original = bytearray(raw[:extent])
            for position, pointer in refs:
                U32.pack_into(original, position, pointer)
            for message, _, pointer in edition[digest]:
                U32.pack_into(original, message + INS.size, pointer)
            for _, _, position, pointer, _ in branch:
                U32.pack_into(original, position, pointer)
            body = bytes(original)
            if pin(body) == digest:
                return body, branch
        fail("edition", "Script is outside the authorized Edo story source scope")

    def inspected(self, raw, config):
        self.validate_config(config)
        origin, bindings = self.stock(raw)
        modifies = [
            U32.unpack_from(raw, position)[0]
            for _, _, position, expected, _ in bindings
            if U32.unpack_from(raw, position)[0] != expected
        ]
        if modifies:
            start = min(modifies)
            if not len(origin) <= start < len(raw):
                fail(
                    "edition",
                    "Inline branch change must append its exact native literal",
                )
            known = bytearray(raw[:start])
            for _, _, position, pointer, _ in bindings:
                U32.pack_into(known, position, pointer)
            initial = bytes(known)
        else:
            initial = raw
        legacy = self.baseline.parse(initial, BASE)
        original = self.baseline._qualified_source(initial, "edo")[0]
        if original != origin:
            fail("edition", "Edo inline branch and legacy source bindings differ")
        units, metas = [], {}
        for message, slot, position, pointer, setter in bindings:
            speaker = None
            if setter is not None:
                # The stock hash and site bind the adjacent 201 to the entire local call.
                value = text_at(origin, setter + INS.size)
                if pin(value.encode()) == NAME_OPERAND_SHA256:
                    speaker = PROTAGONIST
                else:
                    label = label_class(value)
                    if label is None:
                        fail("snapshot", "The local branch label has changed")
                    speaker = label[1]
            original_text = text_at(origin, position)
            current_text = text_at(raw, position)
            source, current = scopes(original_text), scopes(current_text)
            if (
                not source
                or [item[0] for item in source] != [item[0] for item in current]
                or CONTROL.findall(original_text) != CONTROL.findall(current_text)
            ):
                fail("projection", "Edo inline branch segmentation or controls changed")
            intended = original_text
            for (ordinal, a, b, _), (_, _, _, text) in reversed(
                tuple(zip(source, current, strict=True))
            ):
                if text_value(original_text[a:b]) != text_value(text):
                    fail("shape", "Cannot switch text and punctuation fragments")
                intended = intended[:a] + text + intended[b:]
                units.append(
                    Unit(key_for(message, slot, ordinal), text, speaker=speaker)
                )
            if intended != current_text:
                fail("projection", "Edo inline branch changed surrounding bytes")
            metas[position] = (
                message,
                slot,
                pointer,
                original_text,
                source,
                current_text,
            )
        if self.compose(initial, metas, {}) != raw:
            fail(
                "edition",
                "Edo inline branch edit is outside the canonical native projection",
            )
        return legacy, units, metas

    @staticmethod
    def compose(base, metas, change):
        native = bytearray(base)
        for position, (
            message,
            slot,
            original_pointer,
            original,
            spans,
            current,
        ) in metas.items():
            if U32.unpack_from(native, position)[0] != original_pointer:
                fail("projection", "Base Edo native branch argument pointer changed")
            desired = original
            actual = {ordinal: text for ordinal, _, _, text in scopes(current)}
            for ordinal, start, end, _ in reversed(spans):
                value = change.get(key_for(message, slot, ordinal), actual[ordinal])
                desired = desired[:start] + value + desired[end:]
            if CONTROL.findall(desired) != CONTROL.findall(original):
                fail("control", "Preserve every original inline branch control")
            if desired != original:
                native.extend(bytes(-len(native) % 4))
                U32.pack_into(native, position, len(native))
                native.extend(native_literal(desired))
                if len(native) > MAX_BYTES:
                    fail(
                        "limit",
                        "Edo inline branch script exceeds its native byte budget",
                    )
        return bytes(native)

    def render(self, document, translations, config):
        if not isinstance(document, Document) or not isinstance(translations, Mapping):
            fail("contract", "Expected a parsed Edo story and bounded edits")
        legacy, extra, metas = self.inspected(document.raw, config)
        current = self.projection(legacy, extra)
        if (
            document.format_id != self.format_id
            or document.units != current
            or document.state is not None
        ):
            fail("snapshot", "Edo branch document snapshot changed")
        allowed = {unit.key: unit.source for unit in current}
        if len(translations) > len(allowed) or not set(translations) <= allowed.keys():
            fail("mapping", "Unknown Edo story or branch unit")
        visible = {
            key: value
            for key, value in translations.items()
            if key.startswith("branch-")
        }
        for value in visible.values():
            if (
                not visible_span(value)
                or "#" in value
                or "@" in value
                or "\n" in value
                or value.strip() != value
            ):
                fail("literal", "Inline branch translation must be plain visible text")
        for key, value in visible.items():
            src = allowed[key]
            if not text_value(src) and not re.fullmatch(r"[.,!?]{1,16}", value):
                fail("punctuation", "Keep a punctuation-only fragment between controls")
        original_units = {
            key: value for key, value in translations.items() if key not in visible
        }
        legacy_body = (
            self.baseline.render(legacy, original_units, BASE)
            if original_units
            else legacy.raw
        )
        output = self.compose(legacy_body, metas, visible)
        verified = self.parse(output, config)
        if [(unit.key, unit.speaker, unit.source) for unit in verified.units] != [
            (unit.key, unit.speaker, translations.get(unit.key, unit.source))
            for unit in current
        ]:
            fail("projection", "Inline branch write changed native dialogue identities")
        return output
