# SPDX-License-Identifier: GPL-3.0-only
"""Additional fixed-source English display fields for the audited Baldr PACs."""

from collections.abc import Mapping
from hashlib import sha256
import re
from plugins.vn_nexas import (
    controlled as base,
    scenario as native,
    baldr_config as tables,
)
from scriptneko.sdk import Document, Unit, FormatError
from .bindings import ROUTES


def guard(condition):
    if not condition:
        raise FormatError(
            "variant", "Unexpected Baldr Sky source row or control sequence"
        )


def unit(number, ordinal, source, speaker):
    return Unit(f"string-{number}", source, speaker=speaker, order=ordinal)


def mode(value):
    # Two anomalous source literals share the same four-byte prefix.
    # Preserve it verbatim, without assigning it a meaning.
    match = re.fullmatch(r"(@v[0-9]{8})(@s0003)(@mo4)(.+)", value)
    guard(match is not None)
    commands = []
    prefix = "".join(base.token_packet(commands, match[i]) for i in (1, 2, 3))
    body = match[4]
    guard(
        body.strip() and body.isprintable() and "@" not in body and "[[NX" not in body
    )
    return prefix + body, tuple(commands)


class Script(base.NexasControlledDialogue):
    format_id = "vn_nexas_baldr_rows:script"

    def parse(self, raw, config):
        previous = super().parse(raw, config)
        instruction_count = native.U32.unpack_from(raw)[0]
        fingerprint = sha256(raw[: 8 + 8 * instruction_count]).hexdigest()
        guard(fingerprint in ROUTES)
        extra, opaque = ROUTES[fingerprint]
        if not extra and not opaque:
            return previous
        spans, calls = native.strings_and_calls(raw)
        selected = dict(calls)
        fields = []
        units = []
        present = set()
        for prior, field in zip(previous.units, previous.state.fields, strict=True):
            i = int(prior.key[7:])
            if i in opaque:
                continue
            guard(i not in extra)
            present.add(i)
            units.append(unit(i, len(units), prior.source, prior.speaker))
            fields.append(field)
        for i in sorted(extra.keys() | opaque.keys()):
            guard(i not in present and 0 <= i < len(spans))
            value = native.decode_field(raw, spans[i])
            guard(bool(value))
            actor = None
            if i in opaque:
                guard(selected.get(i) == opaque[i] and 0 <= opaque[i] < len(spans))
                actor = native.decode_field(raw, spans[opaque[i]])
                guard(bool(actor) and len(actor) <= 160 and actor.isprintable())
                source, controls = mode(value)
            else:
                guard(i not in selected and not re.search(r"@(?!n)", value))
                projected = base.project(value)
                guard(projected is not None)
                source, controls = projected
            units.append(unit(i, len(units), source, actor))
            fields.append(base.Field(*spans[i], controls))
        return Document(
            self.format_id,
            raw,
            tuple(units),
            base.State(previous.state.digest, tuple(fields)),
        )


COLUMNS = {**tables.TABLES, "system.dat": (5, 27, 28)}
MARK = re.compile(r"@V[A-Za-z]+_Mascot_[0-9]{2}@r@@|@n|[%~|]")
FORBIDDEN = re.compile(r"[\x00-\x1f\x7f<>\[\]{}%#\\|~^@]")


def display(value, table):
    packets = []
    parts = []
    cursor = 0
    guard("[[NX" not in value)
    for m in MARK.finditer(value):
        if m[0].startswith("@V"):
            guard(table == "mascotmessage.dat" and m.start() == 0)
        plain = value[cursor : m.start()]
        guard(not FORBIDDEN.search(plain))
        parts.extend((plain, base.token_packet(packets, m[0])))
        cursor = m.end()
    guard(not FORBIDDEN.search(value[cursor:]))
    parts.append(value[cursor:])
    out = "".join(parts)
    guard(base.TOKEN.sub("", out).strip())
    return out, tuple(packets)


class Table:
    format_id = "vn_nexas_baldr_rows:table"
    api_version = 1
    version = "1.0.0"

    @staticmethod
    def validate_config(config):
        guard(
            isinstance(config, Mapping)
            and set(config) == {"table"}
            and type(config["table"]) is str
            and config["table"] in COLUMNS
        )

    def parse(self, raw, config):
        self.validate_config(config)
        table = config["table"]
        _, types, rows = tables.parse_rows(raw)
        guard(all(c < len(types) and types[c] == 1 for c in COLUMNS[table]))
        if table == "system.dat":
            guard(len(rows) == 1 and len(types) == 496)
        units = []
        fields = []
        for i, row in enumerate(rows):
            for col in COLUMNS[table]:
                a, b, value = row[col]
                if not value.strip():
                    continue
                source, controls = display(value, table)
                units.append(Unit(tables.key(i, col), source, order=len(units)))
                fields.append(base.Field(a, b - 1, controls))
        return Document(
            self.format_id,
            raw,
            tuple(units),
            base.State(sha256(raw).digest(), tuple(fields)),
        )

    def render(self, document, translations, config):
        guard(type(document) is Document and isinstance(translations, Mapping))
        prev = self.parse(document.raw, config)
        guard(
            base.same(document, prev)
            and translations.keys() <= {u.key for u in prev.units}
        )
        chunks = []
        at = 0
        expected = []
        size = len(prev.raw)
        for u, field in zip(prev.units, prev.state.fields, strict=True):
            target = translations.get(u.key, u.source)
            expected.append((u.key, target))
            if target == u.source:
                continue
            guard(type(target) is str)
            plain = base.TOKEN.sub("", target)
            guard(plain.strip() and not FORBIDDEN.search(plain))
            new = base.decode_target(target, u.source, field.controls)
            size += len(new) - (field.end - field.start)
            guard(size <= tables.MAX_NATIVE_BYTES)
            chunks.extend((prev.raw[at : field.start], new))
            at = field.end
        if not chunks:
            return prev.raw
        chunks.append(prev.raw[at:])
        result = b"".join(chunks)
        guard([(u.key, u.source) for u in self.parse(result, config).units] == expected)
        return result


class MascotTable(Table):
    """Expose the native role token only on explicitly tagged mascot entries."""

    format_id = "vn_nexas_baldr_rows:mascot-speakers"
    # The last alias is the exact native voice tag, not a normalized cast name.
    aliases = ("Rain", "Nanoha", "Chinatsu", "Aki", "Makoto", "Sora", "Noi", "Sizeru")

    @staticmethod
    def validate_config(config):
        Table.validate_config(config)
        guard(config["table"] == "mascotmessage.dat")

    def parse(self, raw, config):
        doc = super().parse(raw, config)
        guard(len(doc.units) == 123 * len(self.aliases))
        units = []
        for i, (row, field) in enumerate(zip(doc.units, doc.state.fields, strict=True)):
            group, slot = divmod(i, 123)
            guard(row.key == tables.key(i, 0))
            cues = [native for _, native in field.controls if native.startswith("@V")]
            if slot < 73:
                guard(not cues)
                units.append(row)
                continue
            alias = self.aliases[group]
            guard(cues == [f"@V{alias}_Mascot_{slot - 72:02d}@r@@"])
            units.append(Unit(row.key, row.source, order=row.order, speaker=alias))
        return Document(self.format_id, raw, tuple(units), doc.state)


def setup(context):
    context.register_format(Script())
    context.register_format(Table())
    context.register_format(MascotTable())
