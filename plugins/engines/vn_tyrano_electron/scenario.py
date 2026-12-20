"""Original inert Tyrano5 literal spans. SPDX-License-Identifier: GPL-3.0-only

Public syntax facts only: official tag reference and v514 parser boundaries.
No Tyrano engine/parser source copied or evaluated; commands/attributes are opaque.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit
from .archive import same

VARIANT = "tyrano5-ks-utf8-literals-v1"
MAX_BYTES = 64 * 1024**2
MAX_UNITS = 100000
MAX_TEXT = 1000000
MAX_TAGS = 250000
BLOCKS = {"iscript": "endscript", "html": "endhtml", "macro": "endmacro", "ignore": "endignore"}
END_BLOCKS = set(BLOCKS.values())
# Tyrano macro identifiers are tokens, including punctuation/Unicode names.
# Their bodies/parameters remain opaque; this does not implement any macro.
NAME = re.compile(r"[^\s\[\]]+", re.UNICODE)
LANGUAGE_REFERENCE = re.compile(r"\bsf\b|\bfbflang\b|\\(?:u|x)", re.IGNORECASE)


def fail(code, message):
    raise FormatError(code, message)


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    key: str
    speaker: str | None


@dataclass(frozen=True)
class Snapshot:
    digest: str
    language: str
    bom: bytes
    text: str
    spans: tuple
    tag_count: int
    opaque_block_lines: int


class TyranoScenario:
    api_version = 1
    format_id = "vn_tyrano_electron:ks"
    version = "1.0.0"

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {"variant", "language"}
                or config["variant"] != VARIANT
                or config["language"] not in {"unfiltered", "fbflang-0-explicit"}):
            fail("config", "Select Tyrano5 UTF-8 literals and an explicit language projection")

    @staticmethod
    def tag(line, position):
        start, depth = position, 0
        while position < len(line) and position - start <= 65536:
            char = line[position]
            if char == "[":
                depth += 1
                if depth > 32:
                    fail("limit", "Tyrano tag nesting exceeds 32")
            elif char == "]":
                depth -= 1
                if depth == 0:
                    body = line[start + 1:position].strip()
                    name = NAME.match(body)
                    if name is None:
                        fail("syntax", "Unsupported Tyrano tag name")
                    return position + 1, name[0].lower()
            position += 1
        fail("syntax", "Unterminated/multiline or oversized Tyrano tag")

    def parse(self, raw, config, *, _on_tag=None):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw) > MAX_BYTES:
            fail("limit", "Tyrano scenario exceeds 64 MiB")
        bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
        try:
            text = raw[len(bom):].decode("utf-8", "strict")
        except UnicodeError as error:
            raise FormatError("encoding", "Tyrano literal editing requires plain UTF-8") from error
        if ("\ufeff" in text or any(char in text for char in "\v\f\x85\u2028\u2029")
                or re.search(r"\r(?!\n)", text)
                or any(ord(char) < 32 and char not in "\r\n\t" for char in text)):
            fail("encoding", "Unsupported binary/control or line-ending representation")
        units, spans = [], []
        offset, tag_count, opaque_lines = 0, 0, 0
        speaker, block, comment = None, None, False
        conditions = []
        language = config["language"]
        def condition(name, body):
            if name not in {"if", "elsif", "else", "endif"}:
                return
            if name == "if":
                if len(conditions) >= 128:
                    fail("limit", "Tyrano conditional nesting exceeds 128")
                # Only the exact admitted equality is evaluated. Other sf or
                # fbflang spellings (spacing, brackets, escapes, computed keys)
                # make the entire conditional opaque, including its else arm.
                is_language = LANGUAGE_REFERENCE.search(body) is not None
                match = re.fullmatch(r"""if\s+exp\s*=\s*(["'])sf\.fbflang\s*==\s*(\d+)\1\s*""", body)
                active = bool(match and not match[2].lstrip("0")) if is_language else True
                conditions.append([is_language, active, active, is_language and match is None, False])
            elif name == "endif":
                if not conditions:
                    fail("syntax", "Unexpected Tyrano conditional terminator")
                conditions.pop()
            else:
                if not conditions:
                    fail("syntax", "Tyrano branch requires its opening conditional")
                frame = conditions[-1]
                if frame[4]:
                    fail("syntax", "A Tyrano conditional cannot branch after else")
                if name == "else":
                    # The language projection admits an explicit equality to0,
                    # never an inferred complement/default language branch.
                    frame[1] = False if frame[0] else True
                    frame[2] = True
                    frame[4] = True
                elif frame[0]:
                    match = re.fullmatch(r"""elsif\s+exp\s*=\s*(["'])sf\.fbflang\s*==\s*(\d+)\1\s*""", body)
                    if match is None:
                        frame[3] = True
                    frame[1] = bool(match and not match[2].lstrip("0") and not frame[2])
                    frame[2] = frame[2] or frame[1]
                elif LANGUAGE_REFERENCE.search(body) is not None:
                    # Mixed story/language chains are deliberately not inferred.
                    frame[0], frame[1], frame[3] = True, False, True
        def selected_language():
            return language == "unfiltered" or (
                any(frame[0] for frame in conditions)
                and all(frame[1] and not frame[3] for frame in conditions))
        for number, physical in enumerate(text.splitlines(keepends=True), 1):
            line = physical.removesuffix("\n").removesuffix("\r")
            stripped = line.strip()
            if block:
                opaque_lines += 1
                if stripped in {"[" + block + "]", "@" + block}:
                    block = None
                offset += len(physical)
                continue
            if comment:
                opaque_lines += 1
                if stripped == "*/":
                    comment = False
                offset += len(physical)
                continue
            if stripped == "/*":
                comment = True
                opaque_lines += 1
                offset += len(physical)
                continue
            if not stripped or stripped.startswith((";", "*", "_")):
                offset += len(physical)
                continue
            if stripped.startswith("#"):
                label = stripped[1:].split(":", 1)[0].strip()
                speaker = label if label and len(label) <= 200 and not any(c in label for c in "[]<>") else None
                offset += len(physical)
                continue
            if stripped.startswith("@"):
                name = NAME.match(stripped[1:])
                if name is None:
                    fail("syntax", "Unsupported Tyrano command line")
                tag_count += 1
                if name[0].lower() in BLOCKS:
                    block = BLOCKS[name[0].lower()]
                elif name[0].lower() in END_BLOCKS:
                    fail("syntax", "Unexpected Tyrano block terminator")
                else:
                    if _on_tag is not None:
                        at = line.index("@") + 1
                        _on_tag(number, line, offset, at, len(line), name[0].lower(), selected_language())
                    condition(name[0].lower(), stripped[1:].strip())
                offset += len(physical)
                continue
            position, segment_start, slot = 0, 0, 0
            def literal(start, end, token_slot):
                segment = line[start:end]
                left = len(segment) - len(segment.lstrip())
                right = len(segment.rstrip())
                core = segment[left:right]
                # HTML/expression-like text remains opaque; only direct text.
                if not core or any(char in core for char in "<>") or len(core) > MAX_TEXT or not selected_language():
                    return
                key = f"line-{number:06d}:span-{token_slot:04d}"
                spans.append(Span(offset + start + left, offset + start + right, key, speaker))
                units.append(Unit(key, core, speaker=speaker, order=len(units)))
                if len(units) > MAX_UNITS:
                    fail("limit", "Tyrano scenario exceeds 100000 literal units")
            while position < len(line):
                if line[position] != "[":
                    position += 1
                    continue
                literal(segment_start, position, slot)
                end, name = self.tag(line, position)
                tag_count += 1
                if tag_count > MAX_TAGS:
                    fail("limit", "Tyrano scenario exceeds its control-token budget")
                slot += 1
                if name in BLOCKS:
                    # Embedded program/macro bodies require isolated mode markers.
                    if line[end:].strip():
                        fail("syntax", "Inline Tyrano program/block bodies are outside this variant")
                    block = BLOCKS[name]
                    segment_start = len(line)
                    position = len(line)
                elif name in END_BLOCKS:
                    fail("syntax", "Unexpected Tyrano block terminator")
                else:
                    if _on_tag is not None:
                        _on_tag(number, line, offset, position + 1, end - 1, name, selected_language())
                    condition(name, line[position + 1:end - 1].strip())
                    segment_start = end
                    position = end
            if segment_start < len(line):
                literal(segment_start, len(line), slot)
            offset += len(physical)
        if block or comment or conditions:
            fail("syntax", "Unterminated Tyrano opaque block/comment")
        if tag_count > MAX_TAGS:
            fail("limit", "Tyrano scenario exceeds its control-token budget")
        state = Snapshot(sha256(raw).hexdigest(), language, bom, text, tuple(spans), tag_count, opaque_lines)
        return Document(self.format_id, raw, tuple(units), state)

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail("snapshot", "Tyrano render requires its original document and literal map")
        baseline = self.parse(document.raw, config)
        if not same(document, baseline):
            fail("snapshot", "Tyrano document differs from its canonical source snapshot")
        known = {unit.key: unit for unit in baseline.units}
        if any(type(key) is not str or key not in known for key in translations):
            fail("unknown_key", "Tyrano replacement references an unknown literal")
        for key, value in translations.items():
            if type(value) is not str or len(value) > MAX_TEXT:
                fail("text", "Tyrano replacement must be bounded Unicode text")
            try:
                value.encode("utf-8", "strict")
            except UnicodeError as error:
                raise FormatError("text", "Tyrano replacement contains invalid Unicode") from error
            if value == known[key].source:
                continue
            if (value != value.strip() or any(ord(c) < 32 or ord(c) == 127 for c in value)
                    or any(c in value for c in "[]<>\ufeff\x85\u2028\u2029")
                    or value.startswith(("@", "*", "#", ";", "_", "/*", "*/"))):
                fail("text", "Tyrano literal cannot introduce commands, markup, controls or edge spacing")
        state = baseline.state
        pieces, cursor = [], 0
        for span in state.spans:
            pieces.extend((state.text[cursor:span.start], translations.get(span.key, known[span.key].source)))
            cursor = span.end
        pieces.append(state.text[cursor:])
        output = state.bom + "".join(pieces).encode("utf-8")
        if len(output) > MAX_BYTES:
            fail("limit", "Changed Tyrano scenario exceeds 64 MiB")
        checked = self.parse(output, config)
        expected = [(unit.key, translations.get(unit.key, unit.source), unit.speaker, unit.gender)
                    for unit in baseline.units if translations.get(unit.key, unit.source) != ""]
        actual = [(unit.key, unit.source, unit.speaker, unit.gender) for unit in checked.units]
        if actual != expected:
            fail("syntax", "Changed Tyrano literals altered the declared text/control projection")
        return output
