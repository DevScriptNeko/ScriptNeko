"""Synthetic TSV exports with no files to open and no game assets."""

import csv
from dataclasses import replace
from io import StringIO

import pytest

from plugins.vn_rugp.atlas import AtlasFormat
from scriptneko.formats import FormatRegistry, FormatError
from scriptneko.sdk import PluginContext
from scriptneko.sdk.testing import exercise


_ATLAS = ("item_id game_id category item_type safe_single wav_name speaker_label canonical_speaker "
          "canonical_speakers_json attribution duration_ms channels script_volume script_offset command_order "
          "clip_order context_label text_ja text_en text_zh").split()
_INDEX = ("item_id game_id category wav_name speaker_label canonical_speaker canonical_speakers_json "
          "attribution safe_single duration_ms script_volume script_offset command_order clip_order context_label "
          "text_ja text_en text_zh").split()
_TARGET = "scriptneko_translation"
_EN = {"variant": "voice-atlas-v1", "source_language": "en"}
_JA = dict(_EN, source_language="ja")
_FORMAT = AtlasFormat()
_ID = "vn_rugp:atlas"


def _row(i="1", **changes):
    row = dict(item_id=i, game_id="sample", category="voice", item_type="clip", safe_single="1",
               wav_name=r"\\invalid.invalid\not-opened\a.wav", speaker_label="Blue", canonical_speaker="青",
               canonical_speakers_json='["青"]', attribution="fixture", duration_ms="700", channels="2",
               script_volume="vol-1", script_offset="48", command_order="0", clip_order=i,
               context_label='Where is "there"?', text_ja=r"そこ\nです", text_en=r'Over "there"\nnow',
               text_zh="位置")
    row.update(changes)
    return row


def _tsv(columns, *rows, eol="\n", final=True, bom=True):
    stream = StringIO(newline="")
    writer = csv.writer(stream, delimiter="\t", lineterminator=eol)
    writer.writerow(columns)
    writer.writerows([[row.get(c, "") for c in columns] for row in rows])
    text = stream.getvalue()
    return (text if final else text[:-len(eol)]).encode("utf-8-sig" if bom else "utf-8")


@pytest.mark.parametrize("columns", [_ATLAS, _INDEX])
@pytest.mark.parametrize("config", [_EN, _JA])
def test_sdk_grouped_clips_and_append_only(columns, config):
    rows = [_row(), _row("2", category="music", script_offset=""),
            _row("3", command_order="1", text_en="Next", text_ja="次"), _row("4")]
    raw = _tsv(columns, *rows)
    doc = _FORMAT.parse(raw, config)
    a, b = doc.units
    assert _FORMAT.api_version == 1 and _FORMAT.format_id == _ID
    assert a.source == rows[0]["text_" + config["source_language"]]
    assert (a.speaker, a.target, b.target) == ("Blue", None, None)
    assert (a.order, b.order) == (0, 1)
    assert _FORMAT.render(doc, {}, config) == raw
    value = 'Łąka "tu"\\n次'
    edits = {a.key: value}
    context = PluginContext("vn_rugp")
    context.register_format(_FORMAT)
    exercise(context, formats=[(_ID, raw, config, edits)])
    extension = _FORMAT.render(doc, edits, config)
    assert extension == _tsv(columns + [_TARGET], *[
        dict(r, scriptneko_translation=value if i in (0, 3) else "") for i, r in enumerate(rows)])
    fresh = AtlasFormat().parse(extension, config)
    assert [(u.key, u.source, u.speaker) for u in fresh.units] == [
        (u.key, u.source, u.speaker) for u in doc.units]
    assert [u.target for u in fresh.units] == [value, None]
    assert _FORMAT.render(fresh, edits, config) == extension
    second = _FORMAT.render(fresh, {b.key: "Następny"}, config)
    assert second.count(_TARGET.encode()) == 1
    assert [u.target for u in AtlasFormat().parse(second, config).units] == [value, "Następny"]


@pytest.mark.parametrize("columns", [_INDEX, _ATLAS])
@pytest.mark.parametrize("final", [False, True])
@pytest.mark.parametrize("bom", [False, True])
def test_keep_original_quoting_line_endings_target_only(columns, final, bom):
    raw = _tsv(columns + [_TARGET], _row(scriptneko_translation=r"A\nB"), eol="\r\n",
               final=final, bom=bom).replace(b"\tsample\t", b'\t"sample"\t')
    registry = FormatRegistry()
    registry.register(_FORMAT)
    doc = registry.parse(_ID, raw, _JA)
    assert _FORMAT.render(doc, {}, _JA) == raw
    u, = doc.units
    assert registry.render(doc, {u.key: r"C\nD"}, _JA) == raw.replace(b"A\\nB", b"C\\nD")


@pytest.mark.parametrize("change", [
    dict(category="voice_untagged"), dict(category="voice_group"), dict(safe_single="0"),
    dict(speaker_label="Red"), dict(speaker_label=""), dict(canonical_speaker="Other"),
    dict(canonical_speakers_json='["青","黄"]'), dict(canonical_speakers_json="{}"),
    dict(canonical_speakers_json="invalid"), dict(canonical_speakers_json="[]"),
])
def test_no_guessed_speaker_and_disagreements_disable_attribution(change):
    doc = _FORMAT.parse(_tsv(_INDEX, _row(), _row("2", **change), _row("3")), _JA)
    assert len(doc.units) == 1
    assert doc.units[0].speaker is None


@pytest.mark.parametrize("difference", [dict(text_en="Different"), dict(text_ja="違う"),
                                       dict(text_zh="Separate"), dict(scriptneko_translation="conflict"),
                                       dict(text_en="")])
def test_clips_must_agree(difference):
    with pytest.raises(FormatError, match="disagree"):
        _FORMAT.parse(_tsv(_INDEX + [_TARGET], _row(), _row("2", **difference)), _JA)


def test_identity_order_and_language_selection():
    rows = [_row(), _row("2", game_id="other"), _row("3", script_volume="volume-2"),
            _row("4", script_offset="52"), _row("5", command_order="7"),
            _row("6", command_order="8", text_en="")]
    original = _FORMAT.parse(_tsv(_ATLAS, *rows), _EN)
    fresh = _FORMAT.parse(_tsv(_INDEX, *reversed(rows)), _EN)
    assert len({u.key for u in original.units}) == 5
    assert [u.key for u in original.units] == [u.key for u in reversed(fresh.units)]
    assert len(_FORMAT.parse(_tsv(_INDEX, *rows), _JA).units) == 6
    with pytest.raises(FormatError):
        _FORMAT.parse(_tsv(_INDEX, rows[-1]), _EN)
    with pytest.raises(FormatError):
        _FORMAT.parse(_tsv(_INDEX, _row(category="music")), _EN)


@pytest.mark.parametrize("value", ["", " ", "plain", "no\nLF", "no\tTAB", r"two\nbreaks\n",
                                    "a\\n\u2028b", "a\\n\0", "\ud800\\n", None])
def test_invalid_edits(value):
    doc = _FORMAT.parse(_tsv(_INDEX, _row()), _EN)
    with pytest.raises(FormatError):
        _FORMAT.render(doc, {doc.units[0].key: value}, _EN)


@pytest.mark.parametrize("raw", [
    b"not a table", b"", _tsv(_ATLAS, _row(), _row()), _tsv(_INDEX, _row(script_volume="")),
    _tsv(_INDEX, _row(script_offset="")), _tsv(_INDEX, _row(command_order="")),
    _tsv(_INDEX, _row(game_id="")), _tsv(_INDEX, _row(item_id="")),
    _tsv(_INDEX, _row()).replace(b"sample", b"\xff"), _tsv(_INDEX, _row()).replace(b"sample", b'a"b'),
    _tsv(_INDEX + ["translation"], _row()), _tsv(_ATLAS, _row()).replace(b"\tsample", b"sample"),
    _tsv(_INDEX, _row()).replace(b"sample", b'"a\tb"'), _tsv(_INDEX, _row()).replace(b"sample", b"\0"),
])
def test_invalid_shapes_and_missing_ids(raw):
    with pytest.raises(FormatError):
        _FORMAT.parse(raw, _EN)


def test_no_stale_state_or_foreign_edit():
    raw = _tsv(_INDEX, _row())
    doc = _FORMAT.parse(raw, _EN)
    for candidate in (replace(doc, state=None), replace(doc, raw=raw.replace(b"sample", b"other")),
                      replace(doc, units=()), replace(doc, format_id="other")):
        with pytest.raises(FormatError):
            _FORMAT.render(candidate, {}, _EN)
    with pytest.raises(FormatError):
        _FORMAT.render(doc, {}, _JA)
    with pytest.raises(FormatError):
        _FORMAT.render(doc, {"other": "unknown"}, _EN)
    for invalid in [None, {}, dict(_EN, source_language="zh"), dict(_EN, extra=True)]:
        with pytest.raises(FormatError):
            _FORMAT.parse(raw, invalid)
