"""Owned managed-reference fixtures; no native game resources."""

import json, struct
from dataclasses import replace
import pytest
from test_naninovel_print import parameter, string
from plugins.vn_unity_container import naninovel_script as n
from plugins.vn_unity_container.please_happy_script import (
    PleaseHappyScriptLiterals,
    VARIANT,
    ASSEMBLY,
)
from scriptneko.sdk import FormatError

CONFIG = {"variant": VARIANT}


def refs(name, level):
    return [
        [level, "ReferenceArray", name, -1, False],
        [level + 1, "#49", "#49", -1, False],
        [level + 2, "#222", "size", 4, False],
        [level + 2, "ManagedReference", "data", -1, False],
        [level + 3, "#814", "rid", 8, False],
    ]


def fixture(*, dynamic=False, missing=False, orphan=False):
    main = [
        [0, "#263", "root", -1, False],
        *refs("lines", 1),
        [1, "ManagedReferencesRegistry", "references", -1, False],
    ]
    line = ("GenericTextScriptLine", "Naninovel", ASSEMBLY)
    script_line = [
        [0, "GenericTextScriptLine", "root", -1, False],
        *refs("inlinedCommands", 1),
    ]
    kinds = [
        ("PrintText", "Text"),
        ("AddChoice", "ChoiceSummary"),
        ("ShowToastUI", "Text"),
    ]
    schemas = [[list(line), script_line]]
    for kind, field in kinds:
        nodes = [[0, kind, "root", -1, False], *parameter(field)]
        if kind == "PrintText":
            nodes += parameter("AuthorId")
        schemas.append([[kind, "Naninovel.Commands", ASSEMBLY], nodes])
    raw = json.dumps([main, schemas]).encode()
    prefix = n.MAGIC + struct.pack("<I", len(raw)) + raw
    body = struct.pack("<IqIIq", 1, 1000, 2, 4, 1000) + b"".join(
        string(v) for v in line
    )
    body += struct.pack(
        "<Iqqq", 3, 2999 if missing else 2000, 2001, 2001 if orphan else 2002
    )
    for ordinal, (kind, field) in enumerate(kinds):
        body += struct.pack("<q", 2000 + ordinal) + b"".join(
            string(v) for v in (kind, "Naninovel.Commands", ASSEMBLY)
        )
        value = (
            "Owned <i>styled</i> [wait] text"
            if ordinal == 0
            else "Owned choice" if ordinal == 1 else "Owned toast"
        )
        body += (
            string(value)
            + struct.pack("<I", 1)
            + string("")
            + struct.pack("<I", bool(dynamic and ordinal == 0))
        )
        if dynamic and ordinal == 0:
            body += string("owned_variable")
        if ordinal == 0:
            body += (
                string("OwnedActor")
                + struct.pack("<I", 1)
                + string("")
                + struct.pack("<I", 0)
            )
    return prefix + body


def test_all_typed_display_roles_rich_text_and_native_authors():
    codec = PleaseHappyScriptLiterals()
    raw = fixture()
    doc = codec.parse(raw, CONFIG)
    assert len(doc.units) == 5
    assert sum(u.speaker == "OwnedActor" for u in doc.units) == 3
    assert any(u.key.startswith("choice-") for u in doc.units)
    assert any(u.key.startswith("toast-") for u in doc.units)
    assert codec.render(doc, {}, CONFIG) == raw
    targets = {u.key: "Verified " + u.source for u in doc.units}
    changed = codec.render(doc, targets, CONFIG)
    fresh = codec.parse(changed, CONFIG)
    assert [(u.key, u.source, u.speaker) for u in fresh.units] == [
        (u.key, targets[u.key], u.speaker) for u in doc.units
    ]
    assert string("OwnedActor") in changed
    assert b"<i>" in changed and b"</i>" in changed and b"[wait]" in changed


def test_unknown_references_dynamic_values_and_orphans_are_not_guessed():
    codec = PleaseHappyScriptLiterals()
    with pytest.raises(FormatError):
        codec.parse(fixture(missing=True), CONFIG)
    assert not any(
        u.key.startswith("print-")
        for u in codec.parse(fixture(dynamic=True), CONFIG).units
    )
    assert not any(
        u.key.startswith("toast-")
        for u in codec.parse(fixture(orphan=True), CONFIG).units
    )


def test_controls_and_forged_snapshot_rejected():
    codec = PleaseHappyScriptLiterals()
    doc = codec.parse(fixture(), CONFIG)
    with pytest.raises(FormatError):
        codec.render(doc, {doc.units[0].key: "<b>invented</b>"}, CONFIG)
    with pytest.raises(FormatError):
        codec.render(replace(doc, state=()), {}, CONFIG)
    with pytest.raises(FormatError):
        codec.render(
            replace(doc, raw=doc.raw.replace(b"OwnedActor", b"OtherActor")), {}, CONFIG
        )
