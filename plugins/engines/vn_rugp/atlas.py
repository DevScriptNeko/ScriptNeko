"""Plain voice atlas TSV documents. Paths in cells are always inert text.

Schemas observed in KaramachiA217/muvluv-voice-tools at
2bbedafcd209e0acd959cdfc98c5507f8f594228, muv_voice/core.py,
_write_tsv_exports and export_items. ScriptNeko owns only the final column.
"""

from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
import json
import re

from scriptneko.sdk import Document, FormatError, Unit


VARIANT = "voice-atlas-v1"
_TARGET = "scriptneko_translation"
_SHARED = ("wav_name", "speaker_label", "canonical_speaker", "canonical_speakers_json", "attribution")
_TAIL = ("script_volume", "script_offset", "command_order", "clip_order", "context_label",
         "text_ja", "text_en", "text_zh")
_ATLAS = ("item_id", "game_id", "category", "item_type", "safe_single", *_SHARED,
          "duration_ms", "channels", *_TAIL)
_INDEX = ("item_id", "game_id", "category", *_SHARED, "safe_single", "duration_ms", *_TAIL)
_VOICES = ("voice", "voice_group", "voice_untagged")
_LIMIT = 64 * 1024**2
_BAD = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\ufeff]")


def _column(config):
    if (not isinstance(config, Mapping) or set(config) - {"variant", "source_language", "write_target"}
            or config.get("write_target", True) is not True
            or config.get("variant") != VARIANT or config.get("source_language") not in ("ja", "en")):
        raise FormatError("config", "Select an English or Japanese voice atlas source")
    return "text_" + config["source_language"]


def _rows(raw):
    """Exporter escapes line breaks before TSV quoting. Keep original byte spans."""
    if type(raw) is not bytes or len(raw) > _LIMIT:
        raise FormatError("limit", "Expected a voice atlas TSV up to 64 MiB")
    stream = BytesIO(raw)
    if raw.startswith(b"\xef\xbb\xbf"):
        stream.seek(3)
    while stream.tell() < len(raw):
        start = stream.tell()
        line = stream.readline()
        if line.endswith(b"\n"):
            line = line[:-1].removesuffix(b"\r")
        if not line or line.count(b"\t") not in (17, 18, 19, 20):
            raise FormatError("structure", "Invalid voice atlas TSV row width")
        values = []
        for field in line.split(b"\t"):
            if b'"' in field:
                if len(field) < 2 or not (field.startswith(b'"') and field.endswith(b'"')):
                    raise FormatError("structure", "Invalid voice atlas TSV quote")
                inner = field[1:-1]
                if b'"' in inner.replace(b'""', b''):
                    raise FormatError("structure", "Unescaped voice atlas TSV quote")
                field = inner.replace(b'""', b'"')
            try:
                value = field.decode("utf-8")
            except UnicodeError as exc:
                raise FormatError("encoding", "Voice atlas TSV requires UTF-8") from exc
            if len(value) > 1_000_000 or _BAD.search(value):
                raise FormatError("structure", "Invalid control or oversized voice atlas cell")
            values.append(value)
        end = start + len(line)
        yield tuple(values), start + line.rfind(b"\t") + 1, end


def _identity(row):
    fields = tuple(row[name] for name in ("game_id", "script_volume", "script_offset", "command_order"))
    if any(not value or value.strip() != value or len(value) > 512 for value in fields):
        raise FormatError("identity", "Missing or invalid voice atlas script coordinates")
    # Length-independent framing prevents collisions when an ID contains punctuation.
    return "atlas-" + sha256(json.dumps(fields, separators=(",", ":")).encode()).hexdigest()


def _speaker(row):
    label = row["speaker_label"]
    if (row["category"] != "voice" or row["safe_single"] != "1" or not label.strip()
            or len(label) > 512 or r"\n" in label):
        return None
    canonical = row["canonical_speaker"]
    names = row["canonical_speakers_json"]
    if names:
        try:
            values = json.loads(names)
        except (ValueError, RecursionError):
            return None
        if (not isinstance(values, list) or len(values) != 1
                or not isinstance(values[0], str) or not values[0].strip()
                or canonical and canonical != values[0]):
            return None
        canonical = values[0]
    return label, canonical


def _cell(value, source, key):
    if (type(value) is not str or not value.strip() or len(value) > 1_000_000 or _BAD.search(value)
            or value.count(r"\n") != source.count(r"\n")):
        raise FormatError("control", "Keep visible voice atlas line breaks and nonempty text", key)
    try:
        data = value.encode("utf-8")
    except UnicodeError as exc:
        raise FormatError("encoding", "Invalid voice atlas Unicode", key) from exc
    return b'"' + data.replace(b'"', b'""') + b'"' if b'"' in data else data


class AtlasFormat:
    api_version = 1
    format_id = "vn_rugp:atlas"
    version = "1.0.0"

    @staticmethod
    def validate_config(config):
        _column(config)

    def parse(self, raw, config):
        column = _column(config)
        rows = _rows(raw)
        header, _, header_end = next(rows, ((), 0, 0))
        extended = header[-1:] == (_TARGET,)
        if (header[:-1] if extended else header) not in (_ATLAS, _INDEX):
            raise FormatError("structure", "Expected a voice atlas or index.tsv header")
        groups, speakers, spans, seen = {}, {}, [], set()
        for cells, start, end in rows:
            if len(spans) >= 250_000:
                raise FormatError("limit", "Voice atlas exceeds 250000 rows")
            if len(cells) != len(header):
                raise FormatError("structure", "Voice atlas column count changed")
            row = dict(zip(header, cells, strict=True))
            key = None
            if row["category"] in _VOICES:
                item = row["game_id"], row["item_id"]
                if not item[1].strip() or item in seen:
                    raise FormatError("duplicate_key", "Empty or duplicate voice atlas item")
                seen.add(item)
                key = _identity(row)
                data = row[column], row.get(_TARGET) or None, (row["text_ja"], row["text_en"], row["text_zh"])
                if groups.setdefault(key, data) != data:
                    raise FormatError("conflict", "Clips disagree on source text or translation", key)
                speaker = _speaker(row)
                if speakers.setdefault(key, speaker) != speaker:
                    speakers[key] = None
            spans.append((key, start if extended else end, end))
        units = []
        for key, (source, target, _) in groups.items():
            if not source.strip():
                continue
            if len(units) >= 100_000:
                raise FormatError("limit", "Voice atlas exceeds 100000 utterances")
            speaker = speakers[key]
            units.append(Unit(key, source, target=target, speaker=speaker[0] if speaker else None, order=len(units)))
        if not units:
            raise FormatError("source", "No voice rows in the selected language")
        state = (column, sha256(raw).digest(), extended, header_end, tuple(spans))
        return Document(self.format_id, raw, tuple(units), state)

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            raise FormatError("snapshot", "Expected a voice atlas snapshot and translation mapping")
        fresh = self.parse(document.raw, config)
        if document != fresh or document.state != fresh.state:
            raise FormatError("snapshot", "Voice atlas source or language changed")
        edits = dict(translations)
        if edits.keys() - {unit.key for unit in fresh.units}:
            raise FormatError("unknown_key", "Unknown voice atlas utterance")
        changes, edited_bytes = {}, 0
        for unit in fresh.units:
            if unit.key in edits and (type(edits[unit.key]) is not str or edits[unit.key] != unit.target):
                changes[unit.key] = _cell(edits[unit.key], unit.source, unit.key)
                edited_bytes += len(changes[unit.key])
                if edited_bytes > _LIMIT:
                    raise FormatError("limit", "Voice atlas translations exceed 64 MiB")
        if not changes:
            return document.raw
        _, _, extended, header_end, spans = fresh.state
        raw = fresh.raw
        cursor = 0
        chunks = []
        size = len(raw)
        if not extended:
            extra = b"\t" + _TARGET.encode("ascii")
            chunks.extend((raw[:header_end], extra))
            cursor = header_end
            size += len(extra)
        for key, start, end in spans:
            if extended and key not in changes:
                continue
            cell = changes.get(key, b"")
            size += len(cell) + int(not extended) - (end - start)
            if size > _LIMIT:
                raise FormatError("limit", "Edited voice atlas exceeds 64 MiB")
            chunks.extend((raw[cursor:start], cell if extended else b"\t" + cell))
            cursor = end
        chunks.append(raw[cursor:])
        return b"".join(chunks)
