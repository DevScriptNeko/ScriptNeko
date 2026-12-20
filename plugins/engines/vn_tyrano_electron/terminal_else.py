# SPDX-License-Identifier: GPL-3.0-only
"""Preserve the native empty terminal duplicate-else shape without TJS evaluation."""

from collections.abc import Mapping
from dataclasses import dataclass
import re

from scriptneko.sdk import Document, FormatError
from .archive import same
from .english_ui import TyranoEnglishUi, CONFIG as UI
from .native_lines import TyranoNativeLines, LEGACY, literal_map
from .scenario import TyranoScenario, MAX_BYTES, fail

VARIANT = "tyrano5-terminal-duplicate-else-english-ui-v1"
CONFIG = {"variant": VARIANT}


@dataclass(frozen=True)
class Terminal:
    line: int
    trailing: str


@dataclass(frozen=True)
class Snapshot:
    inner: Document
    terminals: tuple


class TyranoTerminalElseUi:
    api_version = 1
    format_id = "vn_tyrano_electron:ks-terminal-else-english-ui"
    version = "1.0.0"

    @staticmethod
    def validate_config(config):
        if (
            not isinstance(config, Mapping)
            or set(config) != {"variant"}
            or type(config.get("variant")) is not str
            or config["variant"] != VARIANT
        ):
            fail("config", "Select the native empty terminal duplicate-else projection")

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw) > MAX_BYTES:
            fail("encoding", "Native terminal-else requires original bytes")
        bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
        try:
            text = raw[len(bom) :].decode("utf8", "strict")
        except UnicodeError as error:
            raise FormatError(
                "encoding", "Native terminal-else requires UTF-8"
            ) from error
        terminals = []
        for _ in range(33):
            stack, duplicate = [], []

            def observe(number, line, offset, start, end, name, selected):
                if name == "if":
                    stack.append(False)
                elif name == "endif" and stack:
                    stack.pop()
                elif name == "else" and stack:
                    if stack[-1]:
                        duplicate.append((number, line, offset, start, end))
                    stack[-1] = True

            shadow, _ = TyranoNativeLines.shadow(text)
            try:
                TyranoScenario().parse(
                    bom + shadow.encode("utf8"), LEGACY, _on_tag=observe
                )
                break
            except FormatError as error:
                if (
                    str(error) != "A Tyrano conditional cannot branch after else"
                    or len(duplicate) != 1
                    or len(terminals) >= 32
                ):
                    raise
                number, line, offset, start, end = duplicate[0]
                first, last = offset + start - 1, offset + end + 1
                trailing = line[end + 1 :]
                if (
                    text[first:last] != "[else]"
                    or any(c not in " \t" for c in trailing)
                    or not re.match(r"[ \t\r\n]*\[endif\]", text[last:])
                ):
                    raise FormatError(
                        "syntax", "Only an empty terminal duplicate else is qualified"
                    ) from error
                terminals.append(Terminal(number, trailing))
                text = text[:first] + " " * 6 + text[last:]
        else:
            fail("limit", "Too many terminal duplicate-else markers")
        inner = TyranoEnglishUi().parse(bom + text.encode("utf8"), UI)
        return Document(
            self.format_id, raw, inner.units, Snapshot(inner, tuple(terminals))
        )

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document:
            fail("snapshot", "Terminal else requires its original source")
        baseline = self.parse(document.raw, config)
        if not same(document, baseline):
            fail("snapshot", "Native terminal-else snapshot changed")
        targets = literal_map(translations, {u.key for u in baseline.units})
        if not same(document, baseline):
            fail("snapshot", "Native terminal-else snapshot changed during map capture")
        encoded = TyranoEnglishUi().render(baseline.state.inner, targets, UI)
        bom = b"\xef\xbb\xbf" if encoded.startswith(b"\xef\xbb\xbf") else b""
        lines = encoded[len(bom) :].decode("utf8").splitlines(keepends=True)
        for marker in baseline.state.terminals:
            physical = lines[marker.line - 1]
            line = physical.removesuffix("\n").removesuffix("\r")
            suffix = " " * 6 + marker.trailing
            if not line.endswith(suffix):
                fail(
                    "verification",
                    "Terminal else padding moved outside its native line",
                )
            lines[marker.line - 1] = (
                line[: -len(suffix)]
                + "[else]"
                + marker.trailing
                + physical[len(line) :]
            )
        output = bom + "".join(lines).encode("utf8")
        fresh = self.parse(output, config)
        if (
            fresh.units != TyranoEnglishUi().parse(encoded, UI).units
            or fresh.state.terminals != baseline.state.terminals
        ):
            fail(
                "verification", "Native terminal else changed text or control identity"
            )
        if not same(document, baseline):
            fail(
                "snapshot", "Native terminal-else snapshot changed during verification"
            )
        return output
