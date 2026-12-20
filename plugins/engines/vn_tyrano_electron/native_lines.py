# SPDX-License-Identifier: GPL-3.0-only
"""Literal-only projection preserving native Tyrano per-line dropped token tails.

No malformed command is repaired or executed. Original unfinished token bytes
remain immutable while independently complete English literals stay editable.
"""

from dataclasses import dataclass
from hashlib import sha256
from collections.abc import Mapping
import re

from scriptneko.sdk import Document, FormatError
from .archive import same
from .scenario import TyranoScenario, BLOCKS, MAX_BYTES, fail

VARIANT = "tyrano5-native-line-tail-english-literals-v1"
CONFIG = {"variant": VARIANT}
LEGACY = {"variant": "tyrano5-ks-utf8-literals-v1", "language": "fbflang-0-explicit"}


def literal_map(value, known):
    """Freeze one bounded immutable string map before native reconstruction."""
    if not isinstance(value, Mapping) or not 0 <= len(value) <= len(known):
        fail("text", "Native literals require a bounded replacement map")
    count, result = len(value), {}
    for ordinal, pair in enumerate(value.items()):
        if ordinal >= count or type(pair) not in (tuple, list) or len(pair) != 2:
            fail("text", "Native replacement map changed during capture")
        key, text = pair
        if type(key) is not str or key not in known or key in result:
            fail("unknown_key", "Native replacement key is unknown or duplicated")
        if type(text) is not str:
            fail("text", "Native replacement must be immutable Unicode text")
        result[key] = text
    if len(result) != count or len(value) != count:
        fail("text", "Native replacement map changed during capture")
    return result


@dataclass(frozen=True)
class Snapshot:
    source_sha256: str
    original_text: str
    bom: bytes
    inner: Document
    tails: tuple


class TyranoNativeLines:
    api_version = 1
    format_id = "vn_tyrano_electron:ks-native-lines"
    version = "1.0.0"

    @staticmethod
    def validate_config(config):
        from collections.abc import Mapping

        if (
            not isinstance(config, Mapping)
            or set(config) != {"variant"}
            or type(config.get("variant")) is not str
            or config["variant"] != VARIANT
        ):
            fail("config", "Select the explicit native line-tail English projection")

    @staticmethod
    def shadow(text):
        pieces, tails, offset = [], [], 0
        block, comment = None, False
        for number, physical in enumerate(text.splitlines(keepends=True), 1):
            line = physical.removesuffix("\n").removesuffix("\r")
            stripped = line.strip()
            if len(line) > 65536:
                fail(
                    "limit",
                    "Native line-tail projection requires bounded physical lines",
                )
            if block:
                if stripped in {"[" + block + "]", "@" + block}:
                    block = None
            elif comment:
                if stripped == "*/":
                    comment = False
            elif stripped == "/*":
                comment = True
            elif stripped and not stripped.startswith((";", "*", "_", "#")):
                opened = re.fullmatch(
                    r"(?:\[|@)(iscript|html|macro|ignore)(?:\s[^\r\n]*)?\]?", stripped
                )
                if opened and (stripped.startswith("@") or stripped.endswith("]")):
                    block = BLOCKS[opened[1]]
                elif not stripped.startswith("@"):
                    position = 0
                    while (position := line.find("[", position)) >= 0:
                        try:
                            position, _ = TyranoScenario.tag(line, position)
                        except FormatError as error:
                            if (
                                str(error)
                                != "Unterminated/multiline or oversized Tyrano tag"
                            ):
                                raise
                            tail = line[position:]
                            tails.append(
                                (number, offset + position, offset + len(line), tail)
                            )
                            physical = (
                                physical[:position]
                                + " " * len(tail)
                                + physical[len(line) :]
                            )
                            break
            pieces.append(physical)
            offset += len(physical)
        return "".join(pieces), tuple(tails)

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw) > MAX_BYTES:
            fail("limit", "Native scenario exceeds its byte budget")
        bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
        try:
            text = raw[len(bom) :].decode("utf8", "strict")
        except UnicodeError as error:
            raise FormatError(
                "encoding", "Native scenario must be plain UTF-8"
            ) from error
        if (
            "\ufeff" in text
            or any(char in text for char in "\v\f\x85\u2028\u2029")
            or re.search(r"\r(?!\n)", text)
            or any(ord(char) < 32 and char not in "\r\n\t" for char in text)
        ):
            fail("encoding", "Unsupported native control or line-ending representation")
        shadow, tails = self.shadow(text)
        inner = TyranoScenario().parse(bom + shadow.encode("utf8"), LEGACY)
        return Document(
            self.format_id,
            raw,
            inner.units,
            Snapshot(sha256(raw).hexdigest(), text, bom, inner, tails),
        )

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document:
            fail("snapshot", "Native lines require their original document")
        baseline = self.parse(document.raw, config)
        if not same(document, baseline):
            fail("snapshot", "Native line-tail snapshot changed")
        translations = literal_map(translations, {u.key for u in baseline.units})
        if not same(document, baseline):
            fail("snapshot", "Native line-tail snapshot changed during map capture")
        state = baseline.state
        # Reuse the strict literal/control and replacement-map admission rules.
        canonical = TyranoScenario().render(state.inner, translations, LEGACY)
        rendered = TyranoScenario().parse(canonical, LEGACY)
        replacement = {unit.key: unit.source for unit in rendered.units}
        pieces, cursor = [], 0
        for span in state.inner.state.spans:
            pieces.extend(
                (
                    state.original_text[cursor : span.start],
                    replacement.get(span.key, ""),
                )
            )
            cursor = span.end
        pieces.append(state.original_text[cursor:])
        output = state.bom + "".join(pieces).encode("utf8")
        checked = self.parse(output, config)
        if [(u.key, u.source, u.speaker, u.gender) for u in checked.units] != [
            (u.key, u.source, u.speaker, u.gender) for u in rendered.units
        ]:
            fail("verification", "Native literals changed the control projection")
        if [(row[0], row[3]) for row in checked.state.tails] != [
            (row[0], row[3]) for row in state.tails
        ]:
            fail("verification", "Original native dropped tails must remain byte exact")
        if not same(document, baseline):
            fail("snapshot", "Native line-tail snapshot changed during verification")
        return output
