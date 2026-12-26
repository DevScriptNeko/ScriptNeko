"""Synthetic private review tables, with no game strings or third-party assets."""

import csv
from dataclasses import replace
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

import pytest

from plugins.vn_rugp.review import ChapterReviewFormat
from scriptneko.formats import FormatError, FormatRegistry
from scriptneko.formats.recipes import validate_recipe
from scriptneko.sdk import PluginContext
from scriptneko.sdk.testing import exercise


_EN = {"variant": "agereverse-local-chapter-review-v1", "source_language": "en"}
_JA = dict(_EN, source_language="ja")
_HEADER = ("binding_id", "jp_text", "en_text", "translated_text", "cn_annotations",
           "kind", "review_scope", "jp_utf8_sha256", "en_utf8_sha256", "base_edit_sha256")
_CODEC = ChapterReviewFormat()


def _digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def _row(key="0001", target="Existing", kind="cvm"):
    notes = '["A, B", "C"]'
    base = _digest(json.dumps([target, notes], ensure_ascii=False, separators=(",", ":")))
    return [key, "【青】試験<03>", "【Blue】Test<0A><3C>0A>", target, notes, kind, "fixture",
            _digest("【青】試験\x03"), _digest("【Blue】Test\n<0A>"), base]


def _csv(*rows, header=_HEADER, end="\n"):
    data = StringIO(newline="")
    csv.writer(data, lineterminator=end).writerows([header, *rows])
    return data.getvalue().encode("utf-8")


def test_english_recipe_and_sdk_contract():
    recipe = Path(__file__).parents[1] / "examples/muvluv/review-en.json"
    spec = validate_recipe(json.loads(recipe.read_text(encoding="utf-8")))
    assert spec["config"] == _EN
    assert spec["template_type"] == _CODEC.format_id == "vn_rugp:review"
    context = PluginContext("vn_rugp")
    context.register_format(_CODEC)
    exercise(context, formats=[(_CODEC.format_id, _csv(_row(), _row("0002")), _EN, {"0001": "Nowy"})])


@pytest.mark.parametrize(("config", "text", "speaker"), [
    (_JA, "【青】試験<03>", "青"), (_EN, "【Blue】Test<0A><3C>0A>", "Blue"),
])
def test_only_selected_target_bytes_change_and_preexisting_targets_survive(config, text, speaker):
    registry = FormatRegistry()
    registry.register(_CODEC)
    row = _row()
    row[6] = 'metadata,\r\n"second line"'
    raw = b"\xef\xbb\xbf" + _csv(row, _row("0002", "Keep<01>this", "recovered_message"), end="\r\n").rstrip(b"\r\n")
    raw = raw.replace(b"0001,", b'"0001",').replace(b",cvm,", b',"cvm",')
    doc = registry.parse(_CODEC.format_id, raw, config)
    first, second = doc.units
    assert (first.key, first.source, first.speaker, first.target) == ("0001", text, speaker, "Existing")
    assert second.target == "Keep<01>this"
    assert _CODEC.render(doc, {}, config) == raw
    assert registry.render(doc, {u.key: u.target for u in doc.units}, config) == raw
    new = 'Żółć, "OK"<0A><3C>0A>\\A'
    changed = registry.render(doc, {"0001": new}, config)
    assert changed == raw.replace(b"Existing", '"Żółć, ""OK""<0A><3C>0A>\\A"'.encode())
    reopened = ChapterReviewFormat().parse(changed, config)
    assert reopened.units == (replace(first, target=new), second)
    # base_edit_sha256 remains the original external snapshot's hash.
    assert row[-1].encode() in changed
    cleared = _CODEC.render(reopened, {"0001": ""}, config)
    assert _CODEC.parse(cleared, config).units[0].target == ""
    assert _CODEC.render(reopened, {"0001": new}, config) == changed


def test_no_guessing_between_absent_empty_and_unchanged_sources():
    absent, blank = _row("001"), _row("002", "")
    absent[2] = absent[8] = ""
    blank[2], blank[8] = "", _digest("")
    raw = _csv(absent, blank)
    doc = _CODEC.parse(raw, _EN)
    unit, = doc.units
    assert (unit.key, unit.source, unit.target, unit.speaker, unit.order) == ("002", "", "", None, 0)
    assert len(_CODEC.parse(raw, _JA).units) == 2
    assert _CODEC.render(doc, {"002": "Changed"}, _EN) == raw.replace(
        '【青】試験<03>,,,'.encode(), '【青】試験<03>,,Changed,'.encode())
    with pytest.raises(FormatError):
        _CODEC.render(doc, {"001": "Wrong"}, _EN)
    with pytest.raises(FormatError):
        _CODEC.parse(_csv(absent), _EN)


@pytest.mark.parametrize("value", [
    "<3c>", "<0a>", "raw<", "<000A>", "<41>", "<110000>", "<D800>",
    "【A<2060>B】", "【A<2060>【B】", "<03>", "\n", "\x01", "\u2060", "\ud800", None,
])
def test_reject_ambiguous_raw_or_forbidden_targets(value):
    doc = _CODEC.parse(_csv(_row()), _EN)
    with pytest.raises(FormatError):
        _CODEC.render(doc, {"0001": value}, _EN)


def test_cstring_control_and_literal_less_than_are_not_double_decoded():
    doc = _CODEC.parse(_csv(_row(kind="cstring")), _JA)
    value = "<03><2060><3C>03>"
    changed = _CODEC.render(doc, {"0001": value}, _JA)
    assert _CODEC.parse(changed, _JA).units[0].target == value
    assert _CODEC.parse(changed, _EN).units[0].source == "【Blue】Test<0A><3C>0A>"


@pytest.mark.parametrize(("index", "bad"), [
    (0, " "), (1, "Changed"), (2, "<0a>"), (3, "【<2060>】"), (4, "{}"), (4, "[1]"),
    (4, "["), (5, "invalid"), (7, "0" * 64), (8, ""), (9, "bad"),
])
def test_validate_all_source_hashes_including_unselected_language_and_target(index, bad):
    row = _row()
    row[index] = bad
    with pytest.raises(FormatError):
        _CODEC.parse(_csv(row), _EN)


@pytest.mark.parametrize("raw", [
    b"\xff", _csv(_row()) + b'"', _csv(_row()) + b"\n", _csv(_row()[:-1]), _csv(_row() + ["extra"]),
    _csv(_row(), _row()), _csv(_row(), header=_HEADER[:7]), _csv(_row()).replace(b"0001,", b'ab"cd,'),
    _csv(_row()).replace(b"0001,", b'"ab"cd,'), _csv(_row()).replace(b"Existing", b"\xff"),
])
def test_malformed_or_nonlocal_csv_fails_closed(raw):
    with pytest.raises(FormatError):
        _CODEC.parse(raw, _EN)


def test_source_config_and_snapshot_are_immutable():
    raw = _csv(_row())
    doc = _CODEC.parse(raw, _EN)
    with pytest.raises(FormatError):
        _CODEC.render(doc, {"0001": "OK"}, _JA)
    with pytest.raises(FormatError):
        _CODEC.parse(raw, dict(_EN, source_language="jp"))
    for modified in (replace(doc, units=(replace(doc.units[0], source="Other"),)),
                     replace(doc, raw=raw.replace(b"fixture", b"changed")), replace(doc, state=None)):
        with pytest.raises(FormatError):
            _CODEC.render(modified, {"0001": "OK"}, _EN)


def test_many_bindings_explicit_same_as_source_and_no_cross_row_edits():
    rows = [_row(str(n), target=f"Old {n}") for n in range(1200)]
    raw = _csv(*rows)
    doc = _CODEC.parse(raw, _EN)
    edits = {u.key: u.source if u.order % 2 else f'Żółć, "{u.key}"' for u in doc.units[::3]}
    changed = _CODEC.render(doc, edits, _EN)
    for row in rows:
        if row[0] in edits:
            row[3] = edits[row[0]]
    assert changed == _csv(*rows)
    fresh = ChapterReviewFormat().parse(changed, _EN)
    assert [u.source for u in fresh.units] == [u.source for u in doc.units]
    assert [u.target for u in fresh.units] == [row[3] for row in rows]
