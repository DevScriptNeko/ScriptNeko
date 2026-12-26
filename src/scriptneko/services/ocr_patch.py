# SPDX-License-Identifier: GPL-3.0-only
"""ScriptNekoOCR/1 lookup table. See docs/en/features/screen-ocr.md."""

from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import re

from .edits import EditError

MAX_ENTRIES = 100_000
MAX_TEXT_BYTES = 16_384
MAX_TABLE_BYTES = 32 * 1024**2
HEADER = b"ScriptNekoOCR/1\n"
# Frozen across capture and playback, independent of the host Unicode version.
_SPACE = re.compile(r"[\x09-\x0D\x20\x85\xA0\u1680\u2000-\u200B\u2028\u2029\u202F\u205F\u3000\uFEFF]+")
_CONTROL = re.compile(r"[\x00-\x08\x0E-\x1F\x7F-\x84\x86-\x9F]")
# Match ScreenReader.AppendLine on the normalized source. No case folding,
# punctuation removal or general whitespace-insensitive matching.
_CJK = r"[\u3000-\u30ff\u3400-\u9fff\uf900-\ufaff\uff01-\uff9f]"
_SCREEN_SPACE = re.compile(rf"(?<={_CJK}) | (?={_CJK})")


def _validated(text):
    if not isinstance(text, str) or _CONTROL.search(text):
        raise EditError("conflict", "Check the OCR text for invalid characters", {"reason": "ocr_text"})
    try:
        raw = text.encode("utf-8")
    except UnicodeError as exc:
        raise EditError("conflict", "Check the OCR text encoding", {"reason": "ocr_text"}) from exc
    if len(raw) > MAX_TEXT_BYTES:
        raise EditError("too_large", "OCR source or translation exceeds 16 KiB")
    return raw


def translation_table(rows, *, screen_keys=False):
    """Keep original v1 IDs. Optionally add unambiguous OCR renderings."""
    result = BytesIO()
    result.write(HEADER)
    seen = {}
    screens = {}
    count = 0

    def append(key, raw):
        nonlocal count
        count += 1
        if count > MAX_ENTRIES:
            raise EditError("too_large", "More than 100000 OCR lookup keys")
        line = key.encode("ascii") + b"\t" + b64encode(raw) + b"\n"
        if result.tell() + len(line) > MAX_TABLE_BYTES:
            raise EditError("too_large", "The OCR translation table exceeds 32 MiB")
        result.write(line)

    translated = 0
    for index, (identity, source, target) in enumerate(rows, 1):
        if screen_keys and index > MAX_ENTRIES:
            raise EditError("too_large", "More than 100000 recorded OCR entries")
        raw = None if target is None or target == "" else _validated(target)
        if raw and _SPACE.fullmatch(target):
            raw = None
        if not raw and not screen_keys:
            continue
        translated += bool(raw)
        if translated > MAX_ENTRIES:
            raise EditError("too_large", "More than 100000 translated OCR entries")
        _validated(source)
        normalized = _SPACE.sub(" ", source).strip(" ")
        digest = sha256(normalized.encode("utf-8")).hexdigest()
        if not normalized or identity != digest:
            raise EditError("conflict", "OCR text and ID disagree. Review the capture and reimport it.",
                            {"reason": "ocr_id"})
        if screen_keys and digest not in screens:
            compact = _SCREEN_SPACE.sub("", normalized)
            screens[digest] = (sha256(compact.encode("utf-8")).hexdigest(), index)
        if not raw:
            continue
        if digest in seen:
            if seen[digest] != raw:
                raise EditError(
                    "conflict",
                    f"OCR entry {digest[:12]} has different translations. Use one translation for this line.",
                    {"reason": "ocr_duplicate", "id": digest[:12]},
                )
            continue
        seen[digest] = raw
        append(digest, raw)
    if not seen:
        raise EditError("not_found", "Translate at least one line from an imported .ocr.json recording")
    # Resolve exact duplicates across documents first. An untranslated *other*
    # source with the same screen form must not inherit its neighbour's text.
    groups = {}
    for digest, (screen, index) in screens.items():
        target = seen.get(digest)
        previous, first = groups.setdefault(screen, (target, index))
        if previous != target:
            raise EditError(
                "conflict", f"OCR cannot distinguish the spacing of lines {first} and {index}.",
                {"reason": "ocr_spacing", "id": screen[:12], "first": first, "second": index},
            )
    for screen, (target, _) in groups.items():
        if target and screen not in seen:
            append(screen, target)
    return result.getvalue()
