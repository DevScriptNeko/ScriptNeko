# SPDX-License-Identifier: GPL-3.0-only
"""VA-11 Hall-A Steam build 2446240. External scripts only.
Command boundaries as reviewed for ScriptNeko's vn_gamemaker. This adapter
retains malformed stock command fragments verbatim and never evaluates them.
"""

from collections.abc import Mapping
from hashlib import sha256
import re
import unicodedata
from scriptneko.sdk import Document, Unit, FormatError

FMT = "vn_va11_locales:story"
# The short malformed commands occur before a subsequent opener. A missing
# opener at the start of a line is pinned to its complete command shape.
STOCK = r"\[XS:[a-z]+,1\}?(?=\[)|\[RES:(?=\[)|^XS[:：][a-z]+talk[,，]1\]|STOPLIP：\]$"
TAG = r"\[[A-Z_][A-Z_0-9]{0,31}:[^\[\]\r\n]{0,4096}\]"
TOKENS = re.compile(STOCK + "|" + TAG + r"|[#\[\]]")
ROLE = re.compile(r"([^:\[\]#：\r\n]{1,64})[:：]")
VOICE = re.compile(r"\[XS:([a-z]+talk),1\]")
LINES = re.compile(r"[^\r\n]*(?:\r\n|\r|\n|$)")


def check(ok):
    if not ok:
        raise FormatError(
            "structure",
            "Keep VA11 commands, source roles, wrapping anchors and record boundaries",
        )


def clean(text):
    return not any(
        ch in "[]#\n\r\u2028\u2029" or unicodedata.category(ch).startswith("C")
        for ch in text
    )


class Story:
    api_version = 1
    format_id = FMT
    version = "1.0.0"

    def validate_config(self, c):
        check(isinstance(c, Mapping) and not c)

    def parse(self, raw, c):
        self.validate_config(c)
        check(type(raw) is bytes and 0 < len(raw) <= 4 * 1024**2)
        try:
            text = raw.decode("utf-8")
        except UnicodeError:
            raise FormatError("encoding", "Expected UTF-8") from None
        units, spans = [], []
        for number, line in enumerate(LINES.finditer(text)):
            s = line[0].rstrip("\r\n")
            if not s:
                continue
            check(len(s) <= 131072 and number < 100000)
            pos = 1 if number == 0 and s.startswith("\ufeff") else 0
            tokens = list(TOKENS.finditer(s))
            check(len(tokens) <= 4096)
            roles = []
            runs = []
            for j, t in enumerate(tokens):
                check(t[0] not in ("[", "]"))
                voice = VOICE.fullmatch(t[0])
                if voice:
                    roles.append(voice[1])
                runs.append((pos, t.start(), j))
                pos = t.end()
            runs.append((pos, len(s), len(tokens)))
            speaker = None
            first = True
            for start, end, j in runs:
                span = s[start:end]
                trimmed = span.strip(" \t")
                if not trimmed:
                    continue
                start += len(span) - len(span.lstrip(" \t"))
                end -= len(span) - len(span.rstrip(" \t"))
                if first:
                    first = False
                    label = ROLE.match(s, start, end)
                    if label:
                        speaker = label[1].strip()
                        start = label.end()
                        while start < end and s[start] in " \t":
                            start += 1
                    elif len(roles) == 1:
                        speaker = roles[0]
                if start >= end:
                    continue
                value = s[start:end]
                check(clean(value) and len(units) < 100000)
                units.append(
                    Unit(
                        key=f"line-{number:06d}-text-{j:04d}",
                        source=value,
                        speaker=speaker,
                        order=len(units),
                    )
                )
                spans.append((line.start() + start, line.start() + end))
        return Document(FMT, raw, tuple(units), (sha256(raw).digest(), tuple(spans)))

    def render(self, document, translations, c):
        check(type(document) is Document and isinstance(translations, Mapping))
        base = self.parse(document.raw, c)
        check(
            document == base
            and document.state == base.state
            and set(translations) <= {u.key for u in base.units}
        )
        chunks = []
        previous = 0
        text = base.raw.decode("utf8")
        budget = len(base.raw)
        for u, (start, end) in zip(base.units, base.state[1], strict=True):
            target = translations.get(u.key, u.source)
            check(
                type(target) is str
                and 0 < len(target) <= 131072
                and clean(target)
                and target == target.strip(" \t")
            )
            budget += len(target.encode()) - len(u.source.encode())
            check(budget <= 4 * 1024**2)
            chunks.extend([text[previous:start], target])
            previous = end
        chunks.append(text[previous:])
        out = "".join(chunks).encode("utf-8")
        after = self.parse(out, c)
        check(
            [(u.key, u.speaker, u.source) for u in after.units]
            == [
                (u.key, u.speaker, translations.get(u.key, u.source))
                for u in base.units
            ]
        )
        return out


def setup(context):
    context.register_format(Story())
