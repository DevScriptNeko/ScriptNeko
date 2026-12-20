# SPDX-License-Identifier: GPL-3.0-only
"""Preserve two exact malformed Chinese CSV rows while projecting the other records."""

from dataclasses import replace
from hashlib import sha256

from scriptneko.sdk import Document, FormatError, Unit

from .freeze import mapping
from .love_money_named import checked_names, envelope, split
from .love_money_text import (
    SCENARIO_ROW,
    valid_edit,
    parse as parse_csv,
    project,
    render_native,
    unpack,
    validate_replacement,
)
from .simple_textasset import decode, encode
from .snapshot import same


FORMAT = "vn_unity_container:love-money-ch-native-narrators"
VARIANT = "love-money-unity6-ch-native-narrators-v1"
OPAQUE = {
    "text29296": "abaf40ee41231228d96e7827b02159bc044516654634973053f070b0bcd273ab",
    "text34052": "1f0a644ac5ad9042b983b8075140997bf9aba949e59d7fbfde9d0ae2ab71dd8b",
}


def exact_prefix(row):
    key = row.partition(";")[0]
    digest = OPAQUE.get(key)
    return digest is not None and sha256(row.encode("utf8")).hexdigest() == digest


def clean(raw):
    native = decode(raw)
    skipped, remaining = [], []
    for row in native.text.splitlines(keepends=True):
        if exact_prefix(row):
            skipped.append((len(remaining), row))
        else:
            remaining.append(row)
    if len(skipped) > 1:
        raise FormatError(
            "snapshot", "Multiple malformed CSV lines in one Chinese source scene"
        )
    return encode(native, "".join(remaining)) if skipped else raw, tuple(skipped)


def restore(cooked, skipped):
    if not skipped:
        return cooked
    native = decode(cooked)
    rows = native.text.splitlines(keepends=True)
    for at, raw in skipped:
        rows.insert(at, raw)
    return encode(native, "".join(rows))


def project_clean(original, scenario):
    clean_csv, skipped = clean(original)
    return parse_csv(project(clean_csv, scenario)), skipped


def canonical(before, after, scenario):
    first, first_skipped = clean(before)
    second, second_skipped = clean(after)
    if first_skipped != second_skipped:
        raise FormatError(
            "metadata", "Chinese source changed malformed native CSV records"
        )
    validate_replacement(first, second, scenario)


PAIRS = {
    "text29296": "734b2c915a1a2dccf2a05169a59957e9b624f0e683f4abf0d52754cd9d904a46",
    "text34052": "54219ead9f92772e7f3300ecb8582bc3966e274a6cecf70c5d13ad3de393701a",
}


def digest(b):
    return sha256(b).hexdigest()


def extra(original, script):
    _, skipped = clean(original)
    if len(skipped) != 1:
        raise FormatError("snapshot", "Expected one stock row")
    pos, row = skipped[0]
    key, _, cell = row.partition(";")
    if (
        not exact_prefix(row)
        or PAIRS[key] != digest(script)
        or (key, pos) not in {("text29296", 419), ("text34052", 547)}
    ):
        raise FormatError("snapshot", "Unrecognized source or companion")
    tail = '"""\t\r\n' if key == "text29296" else '"""\r\n'
    if not cell.startswith('"""') or not cell.endswith(tail):
        raise FormatError("snapshot", "Invalid outer quotation marks")
    roles = [m[2] for m in SCENARIO_ROW.finditer(decode(script).text) if m[1] == key]
    if len(roles) != 1:
        raise FormatError("identity", "Source must bind exactly once")
    # Preserve the literal interior quote as supplied. Never guess replacement punctuation.
    return Unit(key, cell[3 : -len(tail)], speaker=roles[0], order=pos)


def rebuild(original, script, edits):
    unit = extra(original, script)
    target = edits.get(unit.key, unit.source)
    regular = {k: v for k, v in edits.items() if k != unit.key}
    if target == unit.source:
        doc, held = project_clean(original, script)
        return restore(render_native(doc, regular), held)
    if (
        not isinstance(target, str)
        or len(target) > 65536
        or not valid_edit(unit.source, target)
    ):
        raise FormatError("literal", "Invalid replacement")
    asset = decode(original)
    lines = asset.text.splitlines(keepends=True)
    lines[unit.order] = unit.key + ';"""' + target.replace('"', '""') + '"""\r\n'
    repaired = encode(asset, "".join(lines))
    doc = parse_csv(project(repaired, script))
    result = render_native(doc, regular)
    check = parse_csv(project(result, script))
    match = [(u.source, u.speaker) for u in check.units if u.key == unit.key]
    if match != [(target, unit.speaker)]:
        raise FormatError("metadata", "Translation or speaker mismatch")
    return result


def combined(raw, scenario):
    doc, held = project_clean(raw, scenario)
    if not held:
        return doc.units
    u = extra(raw, scenario)
    if u.order >= len(doc.units) or u.key in {v.key for v in doc.units}:
        raise FormatError("identity", "Changed row order")
    both = doc.units[: u.order] + (u,) + doc.units[u.order :]
    return tuple(replace(v, order=i) for i, v in enumerate(both))


def canonical_recovered(before, after, scenario):
    if clean(before)[1]:
        a = combined(before, scenario)
        b = combined(after, scenario)
        if [(u.key, u.speaker) for u in a] != [(u.key, u.speaker) for u in b]:
            raise FormatError("identity", "Changed key or role")
        edits = {v.key: v.source for u, v in zip(a, b) if u.source != v.source}
        if rebuild(before, scenario, edits) != after:
            raise FormatError("snapshot", "Unexpected bytes outside edited cells")
        return
    canonical(before, after, scenario)


class LoveMoneyChineseText:
    recover_cells = False
    api_version = 1
    format_id = FORMAT
    version = "1.0.0"

    @staticmethod
    def validate_config(config):
        if dict(config) != {"variant": VARIANT}:
            raise FormatError("config", "Select the exact installed Chinese slot")

    def parse(self, raw, config):
        self.validate_config(config)
        names, body = split(raw)
        labels = checked_names(names, locale="ch")
        native, scenario = unpack(body)
        cleaned, skipped = project_clean(native, scenario)
        entries = (
            combined(native, scenario)
            if skipped and self.recover_cells
            else cleaned.units
        )
        try:
            units = tuple(
                replace(u, speaker=labels[u.speaker]) if u.speaker else u
                for u in entries
            )
        except KeyError as exc:
            raise FormatError(
                "identity", "Chinese source narrator ID missing from native table"
            ) from exc
        return Document(FORMAT, raw, units, (names, scenario, cleaned, skipped))

    def render(self, document, edits, config):
        parsed = self.parse(document.raw, config)
        if not same(parsed, document):
            raise FormatError("snapshot", "Chinese source projected document changed")
        names, scenario, cleaned, skipped = parsed.state
        edits = mapping(edits, len(parsed.units))
        if self.recover_cells and skipped:
            original, _ = unpack(split(parsed.raw)[1])
            native = rebuild(original, scenario, edits)
        else:
            native = restore(render_native(cleaned, edits), skipped)
        rebuilt = envelope(names, project(native, scenario))
        fresh = self.parse(rebuilt, config)
        if [(u.key, u.source, u.speaker) for u in fresh.units] != [
            (u.key, edits.get(u.key, u.source), u.speaker) for u in parsed.units
        ]:
            raise FormatError(
                "identity", "Chinese narrator or displayed source changed unexpectedly"
            )
        return rebuilt


class RecoveredChineseText(LoveMoneyChineseText):
    recover_cells = True
