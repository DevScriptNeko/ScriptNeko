# SPDX-License-Identifier: GPL-3.0-only
"""Reviewed registry2 Naninovel literal runs; no expression or command execution."""

import re
from scriptneko.sdk import Document, Unit, FormatError
from . import naninovel_script as native
from .corpse_factory_literals import (
    CorpseFactoryLiterals,
    Cell,
    Field,
    pieces,
    literal,
    fail,
)

FORMAT = "vn_unity_container:please-happy-native-script-literals"
VARIANT = "please-happy-reviewed-naninovel-registry2-literals-v1"
KINDS = {
    "PrintText": ("Text", "print"),
    "AddChoice": ("ChoiceSummary", "choice"),
    "ShowToastUI": ("Text", "toast"),
}
ASSEMBLY = "Elringus.Naninovel.Runtime"


class CommandWalk(native.ScriptWalk):
    def __init__(self, *args):
        super().__init__(*args)
        self.commands = {}

    def registry(self):
        if self.integer() != 2:
            fail("schema", "Select native managed reference registry2")
        for _ in range(self.count(native.MAX_ARRAY)):
            rid = self.integer(8)
            key = tuple(self.string().text for _ in range(3))
            if rid <= 0 or rid in self.commands or key not in self.refs:
                fail("schema", "Unknown or repeated native managed reference")
            self.commands[rid] = (key, self.read(self.refs[key], 2))


def references(value, depth=0):
    if depth > 64:
        fail("limit", "Native command-reference graph exceeds its depth bound")
    if type(value) is dict:
        if set(value) == {"rid"}:
            rid = value["rid"]
            if type(rid) is not int:
                fail("schema", "Native command reference must be an integer")
            return (rid,) if rid > 0 else ()
        return tuple(r for v in value.values() for r in references(v, depth + 1))
    if type(value) is list:
        return tuple(r for v in value for r in references(v, depth + 1))
    return ()


def parse(raw):
    prefix, body, main, refs = native.read_projection(raw)
    walker = CommandWalk(body, refs)
    root = walker.read(main, 0)
    if walker.pos != len(body) or type(root) is not dict or "lines" not in root:
        fail("metadata", "Native Script body is not fully consumed")
    roots = references(root["lines"])
    for rid in roots:
        if (
            rid not in walker.commands
            or walker.commands[rid][0][0]
            not in {
                "GenericTextScriptLine",
                "CommandScriptLine",
                "EmptyScriptLine",
                "CommentScriptLine",
                "LabelScriptLine",
            }
            or walker.commands[rid][0][1:] != ("Naninovel", ASSEMBLY)
        ):
            fail("schema", "Native Script roots must reference typed script lines")
    reached = set()
    pending = list(roots)
    while pending:
        rid = pending.pop()
        if rid in reached:
            continue
        if rid not in walker.commands:
            fail("schema", "Native script line references an absent managed object")
        reached.add(rid)
        pending.extend(references(walker.commands[rid][1]))
    units, fields = [], []
    for rid, (key, value) in walker.commands.items():
        if (
            rid not in reached
            or key[0] not in KINDS
            or key[1:] != ("Naninovel.Commands", ASSEMBLY)
        ):
            continue
        field, role = KINDS[key[0]]
        cell = native.literal(value.get(field))
        if cell is None:
            continue
        actor = native.literal(value.get("AuthorId")) if role == "print" else None
        speaker = (
            actor.text
            if actor is not None and native.AUTHOR.fullmatch(actor.text)
            else None
        )
        runs = pieces(cell.text)
        keys = []
        for ordinal, (a, b) in enumerate(runs):
            if not literal(cell.text[a:b]):
                fail("literal", "Unknown scalar in native display-text literal")
            identity = f"{role}-{rid}-run-{ordinal:03d}"
            keys.append(identity)
            units.append(
                Unit(identity, cell.text[a:b], speaker=speaker, order=len(units))
            )
        if keys:
            fields.append(
                Field(
                    Cell(len(prefix) + cell.start, len(prefix) + cell.end, cell.text),
                    runs,
                    tuple(keys),
                )
            )
    fields.sort(key=lambda f: f.cell.start)
    if any(a.cell.end > b.cell.start for a, b in zip(fields, fields[1:])):
        fail("bounds", "Native text fields overlap")
    return Document(FORMAT, raw, tuple(units), tuple(fields))


class PleaseHappyScriptLiterals(CorpseFactoryLiterals):
    format_id = FORMAT
    variant = VARIANT
    _parse = staticmethod(parse)
