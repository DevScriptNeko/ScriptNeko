"""MSG block snapshots. Preserve commands/tags/order outside dialogue text."""

import re
from .contracts import (
    Document, FormatError, Unit,
    MAX_DOCUMENT_BYTES, MAX_DOCUMENT_UNITS, MAX_UNIT_CHARACTERS,
)
from .text import Text


_KEY_CHARACTERS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_＿")
# Fixed-length token searches retain re.I's Unicode case behavior. No pattern
# scans an arbitrary suffix once for each possible opening marker.
_CONTROL_OPEN = re.compile(r"<NS>|<BUSTUP(?=\s)|<VOICE(?=\s)|<REPORT(?=\s)|<LIPSYNC>|<WAIT>", re.I)
_NAME_OPEN = re.compile(r"<NS>", re.I)
_NAME_END = re.compile(r"<NE>", re.I)
_CONTROL_END = re.compile(r">")
_WAIT = re.compile(r"<WAIT>", re.I)
MAX_MSG_CONTROL_TOKENS = 1000000


def _line_bounds(content):
    """Legacy multiline anchors mean start of input or immediately after LF."""
    start = 0
    while start < len(content):
        newline = content.find("\n", start)
        end = len(content) if newline < 0 else newline
        yield start, end, newline >= 0
        if newline < 0:
            return
        start = newline + 1


def _after_line_end(content, start, end, has_lf):
    carriage = content.find("\r", start, end)
    if carriage >= 0:
        return carriage + (2 if content[carriage:carriage + 2] == "\r\n" else 1)
    return end + 1 if has_lf else None


def _control_spans(body, remaining=None):
    """Yield nonoverlapping legacy control matches with monotone end scans."""
    name_ends = iter(_NAME_END.finditer(body))
    control_ends = iter(_CONTROL_END.finditer(body))
    name_end = next(name_ends, None)
    control_end = next(control_ends, None)
    consumed = 0
    if remaining is None:
        remaining = [MAX_MSG_CONTROL_TOKENS]
    for opening in _CONTROL_OPEN.finditer(body):
        if remaining[0] <= 0:
            raise FormatError("limit", "MSG exceeds 1000000 control tokens")
        remaining[0] -= 1
        if opening.start() < consumed:
            continue
        if _NAME_OPEN.fullmatch(opening[0]):
            while name_end is not None and name_end.start() < opening.end():
                name_end = next(name_ends, None)
            if name_end is None:
                continue
            end = name_end.end()
        elif opening[0].endswith(">"):
            end = opening.end()
        else:
            while control_end is not None and control_end.start() < opening.end():
                control_end = next(control_ends, None)
            # The old \s+[^>]+ requires whitespace and at least one further
            # character before the first >, including another whitespace.
            if control_end is None or control_end.start() < opening.end() + 2:
                continue
            end = control_end.end()
        yield opening.start(), end
        consumed = end


def _dialogue(body, remaining):
    pieces, pending = [], []
    length, pending_length, cursor = 0, 0, 0
    source_start, source_end, wait_start = None, None, None

    def append(fragment, offset):
        nonlocal length, pending_length, pending, source_start, source_end
        if not length:
            stripped_left = fragment.lstrip()
            offset += len(fragment) - len(stripped_left)
            fragment = stripped_left
        stripped = fragment.rstrip()
        if stripped:
            new_length = length + pending_length + len(stripped)
            if new_length > MAX_UNIT_CHARACTERS:
                raise FormatError("limit", "Unit exceeds 1000000 characters")
            pieces.extend(pending)
            pieces.append(stripped)
            if source_start is None:
                source_start = offset
            source_end = offset + len(stripped)
            length = new_length
            pending_length = len(fragment) - len(stripped)
            pending = [fragment[len(stripped):]] if pending_length else []
        elif fragment:
            pending_length += len(fragment)
            # Arbitrarily long final whitespace is removed by legacy strip().
            # If another visible character follows, the size guard rejects it
            # before retaining that whitespace as internal dialogue text.
            if pending_length <= MAX_UNIT_CHARACTERS:
                pending.append(fragment)
            else:
                pending.clear()

    for start, end in _control_spans(body, remaining):
        if start > cursor:
            append(body[cursor:start], cursor)
        if wait_start is None and _WAIT.fullmatch(body, start, end):
            wait_start = start
        cursor = end
    if cursor < len(body):
        append(body[cursor:], cursor)
    source = "".join(pieces)
    if source:
        # Anchor to actual dialogue fragments, never equal text inside a
        # speaker/control. Removed controls inside the span are interleaved.
        start = source_start if source_end - source_start == len(source) and body.startswith(source, source_start) else -1
    else:
        start = wait_start if wait_start is not None else len(body.rstrip())
    name = _NAME_OPEN.search(body)
    end = _NAME_END.search(body, name.end()) if name else None
    speaker = body[name.end():end.start()].strip() if end else None
    return source, start, speaker


def _delimiter_line(value):
    for start, end, _ in _line_bounds(value):
        if value[start] in "{}" or value[start:end].strip() in {"{", "}"}:
            return True
        if value[start] == "@" and start + 1 < end and value[start + 1] in _KEY_CHARACTERS:
            return True
    return False


class MsgFormat:
    api_version = 1
    format_id = "msg"

    def parse(self, raw, config):
        if not isinstance(raw, bytes) or len(raw) > MAX_DOCUMENT_BYTES:
            raise FormatError("limit", "Input must be bytes up to 64 MiB")
        text = Text.decode(raw, config)
        units, spans = [], {}
        declared_keys = []
        remaining_controls = [MAX_MSG_CONTROL_TOKENS]
        key, body_start = None, None
        for line_start, line_end, has_lf in _line_bounds(text.content):
            first = text.content[line_start]
            if first == "@":
                key_end = line_start + 1
                while key_end < line_end and text.content[key_end] in _KEY_CHARACTERS:
                    key_end += 1
                if key_end > line_start + 1:
                    if len(declared_keys) >= MAX_DOCUMENT_UNITS:
                        raise FormatError("limit", "Document exceeds 100000 units")
                    declared_keys.append(text.content[line_start:key_end])
                    if key is None and _after_line_end(text.content, key_end, line_end, has_lf) is not None:
                        key = declared_keys[-1]
            elif first == "{" and key is not None and body_start is None:
                body_start = _after_line_end(text.content, line_start, line_end, has_lf)
            elif first != "}" or body_start is None:
                continue
            else:
                body = text.content[body_start:line_start]
                if key in spans:
                    raise FormatError("duplicate_key", "Duplicate MSG dialogue key", key)
                # Controls at the edges are preserved; interleaved controls
                # still require a custom adapter for a safe source span.
                source, start, speaker = _dialogue(body, remaining_controls)
                if start < 0:
                    raise FormatError("msg_controls", "Interleaved control tags cannot be rewritten safely", key)
                if len(source) > MAX_UNIT_CHARACTERS:
                    raise FormatError("limit", "Unit exceeds 1000000 characters", key)
                units.append(Unit(key, source, speaker=speaker, order=len(units)))
                spans[key] = (body_start + start, body_start + start + len(source))
                key, body_start = None, None
        if declared_keys != [unit.key for unit in units] or (
            not units and text.content.strip()
        ):
            raise FormatError("structure", "No complete MSG dialogue blocks found")
        return Document(self.format_id, raw, tuple(units), (text, spans))

    def render(self, document, translations, config):
        text, spans = document.state
        pieces, cursor = [], 0
        newline = text.newline
        remaining_controls = [MAX_MSG_CONTROL_TOKENS]
        expected_sources = {}
        for key in sorted(translations, key=lambda k: spans[k][0]):
            value = translations[key]
            value = value.replace("\r\n", "\n").replace("\r", "\n")
            if _delimiter_line(value) or next(_control_spans(value, remaining_controls), None) is not None:
                raise FormatError(
                    "msg_controls",
                    "Translation cannot inject block delimiters or control tags",
                    key,
                )
            start, end = spans[key]
            replacement = value.replace("\n", newline)
            expected_sources[key] = replacement.strip()
            pieces.append(text.content[cursor:start])
            pieces.append(replacement)
            cursor = end
        pieces.append(text.content[cursor:])
        rendered = text.encode("".join(pieces))
        # Partial markers can become controls only after adjoining retained
        # edge tags. Validate the joined grammar once, using snapshot encoding.
        try:
            checked = self.parse(rendered, {"encoding": text.encoding})
        except FormatError as error:
            if error.diagnostic.code == "limit":
                raise
            raise FormatError("msg_controls", "Translation changes MSG block or control structure",
                              error.diagnostic.location) from error
        if [unit.key for unit in checked.units] != [unit.key for unit in document.units]:
            raise FormatError("msg_controls", "Translation changes MSG dialogue keys")
        for before, after in zip(document.units, checked.units):
            expected = expected_sources.get(before.key, before.source)
            if after.source != expected or after.speaker != before.speaker:
                raise FormatError("msg_controls", "Translation changes MSG dialogue or speaker controls", before.key)
        return rendered
