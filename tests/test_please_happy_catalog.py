"""Owned native catalogues; no source game metadata or assets."""

import base64, json
from struct import pack, pack_into
import pytest
from test_investigations_catalog import fixture as parent_fixture, option
from plugins.vn_unity_container.please_happy_catalog import (
    PleaseHappyCatalog,
    make_template,
    PREFIX,
)
from scriptneko.sdk import GameAssetError

A = "a" * 32 + ".bundle"
B = "b" * 32 + ".bundle"


def fixture():
    value = json.loads(parent_fixture())
    first = option("owned-a", 17)
    second = option("owned-b", 29)
    value["m_InternalIds"] = [PREFIX + A, PREFIX + B, "Opaque owned resource"]
    value["m_ExtraDataString"] = base64.b64encode(first + second).decode()
    value["m_EntryDataString"] = base64.b64encode(
        pack("<i", 3)
        + pack("<7i", 0, 0, -1, 0, 0, 0, 0)
        + pack("<7i", 1, 0, -1, 0, len(first), 0, 0)
        + pack("<7i", 2, 1, -1, 0, -1, 0, 0)
    ).decode()
    return json.dumps(value, ensure_ascii=False, indent=2).encode()


def test_all_updates_and_repeated_compaction_preserve_originals_and_hashes():
    raw = fixture()
    template = make_template(raw, [A, B])
    before = PleaseHappyCatalog(raw, template)
    assert before.update({}) == raw
    changed = before.update({A: (123456789, 987654321), B: (7654321, 12345678)})
    middle = PleaseHappyCatalog(changed, template)
    again = middle.update({A: (123456788, 987654320)})
    fresh = PleaseHappyCatalog(again, template)
    assert len(again) == len(changed)
    assert fresh.wire.extra.startswith(before.wire.extra)
    assert fresh.wire.rows[2] == before.wire.rows[2]
    assert fresh.active[B]["options"] == middle.active[B]["options"]
    assert all(
        fresh.active[n]["options"]["m_Hash"] == before.active[n]["options"]["m_Hash"]
        for n in (A, B)
    )
    assert fresh.update({A: (17, 17), B: (29, 17)}) == raw


def test_external_template_alias_changes_do_not_mutate_a_validated_catalogue():
    raw = fixture()
    template = make_template(raw, [A])
    c = PleaseHappyCatalog(raw, template)
    template["targets"][0]["entry"] = 2
    changed = c.update({A: (123, 456)})
    assert (
        PleaseHappyCatalog(changed, make_template(raw, [A])).active[A]["options"][
            "m_Crc"
        ]
        == 123
    )


def test_crc_disabling_unknown_records_and_unrelated_entries_are_rejected():
    raw = fixture()
    template = make_template(raw, [A])
    c = PleaseHappyCatalog(raw, template)
    for value in [(0, 1), (True, 1), (1, 0), (-1, 1), (0x100000000, 1)]:
        with pytest.raises(GameAssetError):
            c.update({A: value})
    with pytest.raises(GameAssetError):
        c.update({B: (17, 18)})
    for alter in ("prefix", "tail", "pointer", "wrong-index"):
        value = dict(c.wire.value)
        if alter in ("prefix", "tail"):
            extra = bytearray(c.wire.extra)
            if alter == "prefix":
                extra[30] ^= 1
            else:
                extra.extend(option("owned-orphan", 19))
            value["m_ExtraDataString"] = base64.b64encode(extra).decode()
        else:
            entries = bytearray(c.wire.entries)
            pack_into(
                "<i",
                entries,
                4 + (28 + 16 if alter == "pointer" else 4),
                0 if alter == "pointer" else 999999,
            )
            value["m_EntryDataString"] = base64.b64encode(entries).decode()
        with pytest.raises(GameAssetError):
            PleaseHappyCatalog(json.dumps(value).encode(), template)
