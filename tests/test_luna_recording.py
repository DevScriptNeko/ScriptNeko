# SPDX-License-Identifier: GPL-3.0-only
"""The native Luna editor and Windows OCR recorder share one disk format."""

from base64 import b64encode
from hashlib import sha256
import os

import pytest

from scriptneko.desktop.luna_recording import LunaRecording
from scriptneko.services import ocr_patch


def key(text):
    return sha256(text.encode("utf-8")).hexdigest()


def test_immediate_capture_duplicate_legacy_resume_and_exact_v2_export(tmp_path):
    path = tmp_path / "chapter.OCR.JSON"
    rec = LunaRecording(path)
    assert rec.path == path and path.read_bytes() == b'{"entries":[\n\n]}\n'
    assert len(LunaRecording(path, resume=True)) == 0
    assert rec.capture("\ufeff \t\u3000") == -1
    assert rec.capture("\r\n  今夜\u0085 の\u200b星空\u00a0  ") == 0
    assert rec.capture("今夜 の 星空") == 0
    assert rec.capture('He said "hi"\\') == 1
    assert rec.source(0) == "今夜 の 星空"
    left = '{"id":"' + key(rec.source(0)) + '","text":"今夜 の 星空"'
    right = '{"id":"' + key(rec.source(1)) + '","text":"He said \\"hi\\"\\\\"}'
    v1 = ('{"entries":[\n' + left + '},\n' + right + '\n]}\n').encode()
    assert path.read_bytes() == v1
    editor = LunaRecording(path, resume=True)
    assert editor.translated_count == 0 and editor.translation(1) == ""
    editor.save(0, "Szkic")
    assert LunaRecording(path, resume=True).translation(0) == "Szkic"
    target = '  Gwiazdy „dziś” 🤍\r\n今日は\t\v\f"\\  '
    editor.save(0, target)
    expected = left + ',"translation":"  Gwiazdy „dziś” 🤍\\r\\n今日は\\t\\u000b\\f\\"\\\\  "}'
    assert path.read_bytes() == ('{"entries":[\n' + expected + ',\n' + right + '\n]}\n').encode()
    fresh = LunaRecording(path, resume=True)
    assert fresh.translated_count == 1 and fresh.capture("今夜 の 星空") == 0
    assert fresh.translation(0) == target and fresh.translation(1) == ""
    patch = tmp_path / "translation.snocr"
    fresh.export(patch)
    assert patch.read_bytes() == (b"ScriptNekoOCR/1\n" + key(fresh.source(0)).encode()
                                  + b"\t" + b64encode(target.encode()) + b"\n")
    fresh.save(1, fresh.source(1))
    assert fresh.translated_count == 2
    fresh.save(1, "")
    fresh.save(0, "\t\u200b \u3000")
    assert not fresh.translated_count and path.read_bytes() == v1
    with pytest.raises(ValueError):
        fresh.export(tmp_path / "no-text.snocr")


def test_matching_is_case_and_composition_sensitive(tmp_path):
    rec = LunaRecording(tmp_path / "text.ocr.json")
    for i, raw in enumerate(("é", "e\u0301", "É", "é!", "é é", "éé")):
        assert rec.capture(raw) == i
    spaces = "\t\n\v\f\r \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009"
    spaces += "\u200a\u200b\u2028\u2029\u202f\u205f\u3000\ufeff"
    assert rec.capture("é" + spaces + "é") == 4
    assert rec.capture(" " * 16384 + "é") == 0


def test_stale_writer_recovery_cannot_overwrite_another_session(tmp_path):
    path = tmp_path / "chapter.ocr.json"
    first = LunaRecording(path)
    first.capture("Hello")
    first.save(0, "Old")
    other = LunaRecording(path, resume=True)
    first.save(0, "New")
    latest = path.read_bytes()
    with pytest.raises(OSError):
        other.save(0, "Other")
    with pytest.raises(OSError):
        other.capture("New line")
    with pytest.raises(OSError):
        other.export(tmp_path / "stale.snocr")
    assert len(other) == other.translated_count == 1
    assert other.translation(0) == "Old"
    copy = other.copy_to(tmp_path / "separate.ocr.json")
    assert copy.translation(0) == "Old"
    copy.save(0, "Other")
    assert LunaRecording(copy.path, resume=True).translation(0) == "Other"
    with pytest.raises(OSError):
        other.copy_to(copy.path)
    with pytest.raises(ValueError):
        first.copy_to(path)
    with pytest.raises(OSError):
        LunaRecording(path)
    retained = tmp_path / "existing.snocr"
    retained.write_bytes(b"untouched")
    with pytest.raises(OSError):
        first.export(retained)
    assert retained.read_bytes() == b"untouched"
    assert path.read_bytes() == latest
    assert not (tmp_path / "stale.snocr").exists()
    assert not list(tmp_path.glob(".sn-*"))


def test_failed_replace_and_invalid_values_leave_memory_and_disk_untouched(tmp_path, monkeypatch):
    path = tmp_path / "session.ocr.json"
    rec = LunaRecording(path)
    assert rec.capture("⭐") == 0
    rec.save(0, "a" * 16384)
    before = path.read_bytes()
    with pytest.raises(ValueError):
        rec.export(tmp_path / "wrong.zip")
    with pytest.raises(ValueError):
        LunaRecording(tmp_path / "other.json")
    for bad in (None, "\x00", "\x08", "\x7f", "\x86", "\ud800", "ą" * 8193):
        with pytest.raises(ValueError):
            rec.capture(bad)
        with pytest.raises(ValueError):
            rec.save(0, bad)
    with pytest.raises(ValueError):
        rec.save(-1, "wrong line")

    def denied(*_args):
        raise PermissionError("locked")

    monkeypatch.setattr(os, "replace", denied)
    with pytest.raises(PermissionError):
        rec.save(0, "")
    with pytest.raises(PermissionError):
        rec.capture("Try again")
    assert path.read_bytes() == before and not list(tmp_path.glob(".sn-*"))
    assert len(rec) == rec.translated_count == 1 and rec.translation(0) == "a" * 16384


def test_limits_cover_resume_capture_edits_and_patch(tmp_path, monkeypatch):
    path = tmp_path / "limit.ocr.json"
    rec = LunaRecording(path)
    rec.capture("one")
    rec.capture("two")
    initial = path.read_bytes()
    with monkeypatch.context() as limits:
        limits.setattr(ocr_patch, "MAX_ENTRIES", 1)
        with pytest.raises(ValueError):
            LunaRecording(path, resume=True)
        with pytest.raises(ValueError):
            rec.capture("three")
        assert rec.capture("two") == 1
    with monkeypatch.context() as limits:
        limits.setattr(ocr_patch, "MAX_TABLE_BYTES", len(initial))
        with pytest.raises(ValueError):
            rec.capture("three")
        with pytest.raises(ValueError):
            rec.save(0, "too much")
        assert path.read_bytes() == initial and rec.translation(0) == "" and len(rec) == 2
    rec.save(0, "x" * 1024)
    monkeypatch.setattr(ocr_patch, "MAX_TABLE_BYTES", path.stat().st_size)
    with pytest.raises(ValueError):
        rec.export(tmp_path / "too-big.snocr")


def test_only_canonical_recorder_files_can_be_resumed(tmp_path):
    path = tmp_path / "reject.ocr.json"
    row = ('{"id":"' + key("Hello") + '","text":"Hello"}').encode()
    prefix, suffix = b'{"entries":[\n', b'\n]}\n'
    good = prefix + row + suffix
    for raw in (
        b"", b"\xef\xbb\xbf" + good, good + b"\n", good.replace(b"\n", b"\r\n"),
        good.replace(b"Hello", b"\xff"), good.replace(b"Hello", b"Hi"),
        good.replace(b"Hello", b" Hello"), good.replace(b"Hello", b"\\u0048ello"),
        prefix + row + b",\n" + row + suffix, prefix + row + b",\n" + suffix,
        prefix + row[:-1] + b',"text":"Hello"}' + suffix,
        prefix + b"[" * 1500 + b"]" * 1500 + suffix,
        *(prefix + row[:-1] + extra + b"}" + suffix for extra in (
            b',"translation":null', b',"translation":""', b',"translation":"  "',
            b',"translation":true', b',"unknown":4', b',"translation":"\\u0003"')),
    ):
        path.write_bytes(raw)
        with pytest.raises(ValueError):
            LunaRecording(path, resume=True)
        assert path.read_bytes() == raw
