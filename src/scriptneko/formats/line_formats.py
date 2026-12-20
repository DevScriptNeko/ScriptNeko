"""Span replacement for SC and Unity text dumps; all other bytes survive."""

import json
import re
from .contracts import Document, FormatError, Unit
from .text import Text


class ScFormat:
    api_version = 1
    format_id = "sc"
    pattern = re.compile(
        r"^([ \t]*\.message[ \t]+(\d+)[ \t]+)(?:(\S+-\S+)[ \t]+(\S+)[ \t]+)?([^\r\n]*)(\r?\n|\r)?$",
        re.MULTILINE,
    )

    def parse(self, raw, config):
        text = Text.decode(raw, config)
        units, spans = [], {}
        for match in self.pattern.finditer(text.content):
            key = match[2]
            if key in spans:
                raise FormatError("duplicate_key", "Duplicate SC message ID", key)
            units.append(Unit(key, match[5], speaker=match[4], order=len(units)))
            spans[key] = match.span(5)
        return Document(self.format_id, raw, tuple(units), (text, spans))

    def render(self, document, translations, config):
        text, spans = document.state
        content = text.content
        for key in sorted(translations, key=lambda k: spans[k][0], reverse=True):
            value = translations[key]
            if "\n" in value or "\r" in value:
                raise FormatError(
                    "line_break", "SC text must remain on one physical line", key
                )
            start, end = spans[key]
            content = content[:start] + value + content[end:]
        return text.encode(content)


class UnityFormat(ScFormat):
    format_id = "unity"

    def parse(self, raw, config):
        text = Text.decode(raw, config)
        units, spans, index = [], {}, None
        offset = 0
        for line in text.content.splitlines(keepends=True):
            identity = re.match(r"^\s*(\[\d+\])\s*$", line)
            if identity:
                index = identity[1]
            value = re.match(r'^.*?1 string text = ("(?:[^"\\\r\n]|\\.)*")\s*$', line)
            if "1 string text =" in line and (not value or not index):
                raise FormatError(
                    "structure", "Malformed Unity text or missing index", str(offset)
                )
            if value and index:
                if index in spans:
                    raise FormatError(
                        "duplicate_key", "Duplicate Unity text index", index
                    )
                try:
                    source = json.loads(value[1])
                except ValueError as exc:
                    raise FormatError(
                        "escape", "Invalid Unity string escapes", index
                    ) from exc
                speaker = re.match(r"^\{([^}]+)\}", source)
                units.append(
                    Unit(
                        index,
                        source,
                        speaker=speaker[1] if speaker else None,
                        order=len(units),
                    )
                )
                spans[index] = (offset + value.start(1), offset + value.end(1))
                index = None
            offset += len(line)
        return Document(self.format_id, raw, tuple(units), (text, spans))

    def render(self, document, translations, config):
        return super().render(
            document,
            {k: json.dumps(v, ensure_ascii=False) for k, v in translations.items()},
            config,
        )
