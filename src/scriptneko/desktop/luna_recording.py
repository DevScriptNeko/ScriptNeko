# SPDX-License-Identifier: GPL-3.0-only
"""Local Luna sessions, interchangeable with ScriptNeko OCR's Recording and Patch."""

from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile

from scriptneko.services import ocr_patch

_HEAD = b'{"entries":[\n'
_TAIL = b'\n]}\n'
_MAX_ROW = 8 * ocr_patch.MAX_TEXT_BYTES + 128
_INVALID = "Open an unmodified ScriptNeko .ocr.json recording."


def _path(filename, suffix):
    path = Path(filename).absolute()
    if not path.name.lower().endswith(suffix) or (os.name == "nt" and os.path.isreserved(path)):
        raise ValueError(f"Choose a {suffix} file.")
    return path


def _read(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("Select the original recording file.")
    if not 0 < info.st_size <= ocr_patch.MAX_TABLE_BYTES:
        raise ValueError(_INVALID)
    with path.open("rb") as stream:
        data = stream.read(info.st_size + 1)
    if len(data) != info.st_size:
        raise OSError("Recording changed while reading.")
    return data


def _publish(path, data, *, replace=False, check=None):
    """Flush in the destination directory. New files never replace existing names."""
    with NamedTemporaryFile(dir=path.parent, prefix=".sn-", suffix=".tmp", delete_on_close=False) as tmp:
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
        tmp.close()
        if check:
            check()
        if replace:
            os.replace(tmp.name, path)
        elif os.name == "nt":
            os.rename(tmp.name, path)  # Windows rename fails when the destination exists.
        else:
            os.link(tmp.name, path)


def _source(text):
    if not isinstance(text, str):
        raise ValueError("Expected a text line.")
    # Use the player's fixed whitespace table. Preserve punctuation, case and composition.
    source = ocr_patch._SPACE.sub(" ", text).strip(" ")
    ocr_patch._validated(source)
    return source


def _target(text):
    ocr_patch._validated(text)
    return "" if ocr_patch._SPACE.fullmatch(text) else text


@dataclass(frozen=True, slots=True)
class _Line:
    identity: str
    source: str
    target: str
    wire: bytes

    @classmethod
    def make(cls, identity, source, target=""):
        item = {"id": identity, "text": source}
        if target:
            item["translation"] = target
        # The C# recorder checks the *entire* UTF-8 byte stream before resuming.
        wire = json.dumps(item, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return cls(identity, source, target, wire)


class LunaRecording:
    """One writer on the overlay's UI thread. Indexes remain stable across edits."""

    def __init__(self, path: Path, *, resume=False):
        self.path = _path(path, ".ocr.json")
        self._lines = []
        self._indices = {}
        self.translated_count = 0
        if resume:
            raw = _read(self.path)
            self._load(raw)
        else:
            raw = _HEAD + _TAIL
            _publish(self.path, raw)
        self._digest = sha256(raw).digest()

    def __len__(self):
        return len(self._lines)

    def _line(self, index):
        if type(index) is not int or not 0 <= index < len(self):
            raise ValueError("Choose a recorded line.")
        return self._lines[index]

    def source(self, index):
        return self._line(index).source

    def translation(self, index):
        return self._line(index).target

    def _load(self, raw):
        if not raw.startswith(_HEAD) or not raw.endswith(_TAIL) or len(raw) < len(_HEAD) + len(_TAIL):
            raise ValueError(_INVALID)
        start, stop = len(_HEAD), len(raw) - len(_TAIL)
        # Bound each parse separately; never load a full arbitrary JSON tree.
        while start < stop:
            end = raw.index(b"\n", start)
            if end - start > _MAX_ROW or len(self) >= ocr_patch.MAX_ENTRIES:
                raise ValueError(_INVALID)
            wire = raw[start:end] if end == stop else raw[start:end-1]
            try:
                entry = json.loads(wire.decode("utf-8"))
            except RecursionError as exc:
                raise ValueError(_INVALID) from exc
            if not isinstance(entry, dict):
                raise ValueError(_INVALID)
            source = _source(entry.get("text"))
            target = _target(entry.get("translation", ""))
            identity = sha256(source.encode()).hexdigest()
            line = _Line.make(identity, source, target)
            if (not source or identity in self._indices or wire != line.wire
                    or (end != stop and (raw[end-1] != ord(",") or end+1 >= stop))):
                raise ValueError(_INVALID)
            self._indices[identity] = len(self)
            self._lines.append(line)
            self.translated_count += bool(target)
            start = end + 1

    def _bytes(self):
        # Reuse encoded rows so that a single keystroke does not re-encode every line.
        data = _HEAD + b",\n".join(line.wire for line in self._lines) + _TAIL
        if len(data) > ocr_patch.MAX_TABLE_BYTES:
            raise ValueError("Start a new recording (32 MiB limit).")
        return data

    def _unchanged(self):
        if sha256(_read(self.path)).digest() != self._digest:
            raise OSError("Recording changed in another window. Reopen it or save a separate copy.")

    def _commit(self):
        data = self._bytes()
        digest = sha256(data).digest()
        _publish(self.path, data, replace=True, check=self._unchanged)
        self._digest = digest

    def capture(self, text):
        source = _source(text)
        if not source:
            return -1
        identity = sha256(source.encode()).hexdigest()
        if identity in self._indices:
            return self._indices[identity]
        if len(self) >= ocr_patch.MAX_ENTRIES:
            raise ValueError("Start a new recording (100,000 lines).")
        index = len(self)
        self._lines.append(_Line.make(identity, source))
        try:
            self._commit()
        except (ValueError, OSError):
            self._lines.pop()
            raise
        self._indices[identity] = index
        return index

    def save(self, index, text):
        old = self._line(index)
        target = _target(text)
        if old.target == target:
            return
        self._lines[index] = _Line.make(old.identity, old.source, target)
        try:
            self._commit()
        except (ValueError, OSError):
            self._lines[index] = old
            raise
        self.translated_count += bool(target) - bool(old.target)

    def export(self, path: Path, *, screen_keys=False):
        destination = _path(path, ".snocr")
        table = ocr_patch.translation_table(
            ((row.identity, row.source, row.target) for row in self._lines), screen_keys=screen_keys)
        _publish(destination, table, check=self._unchanged)

    def copy_to(self, path: Path):
        destination = _path(path, ".ocr.json")
        if destination == self.path:
            raise ValueError("Choose a different .ocr.json file.")
        _publish(destination, self._bytes())
        return LunaRecording(destination, resume=True)
