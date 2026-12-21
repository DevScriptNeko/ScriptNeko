"""Pure, reviewable import decisions; no filesystem or database dependencies."""

from dataclasses import asdict


def import_changes(units, entries, baseline=None, *, include_reviewed=False):
    existing = {entry["unit_id"]: entry for entry in entries}
    incoming = {unit.key: unit for unit in units}
    previous = {unit["key"]: unit for unit in (baseline or {}).get("units", [])}
    reviewed = (baseline or {}).get("choices", {})
    changes = []
    for unit in units:
        entry = existing.get(unit.key)
        last = previous.get(unit.key)
        old = None if include_reviewed else last
        if entry is None:
            if old == asdict(unit) and reviewed.get(unit.key) == "keep":
                continue
            changes.append(
                {
                    "key": unit.key,
                    "kind": "new",
                    "incoming": asdict(unit),
                    "current": None,
                }
            )
        else:
            text_changed = entry["source_text"] != unit.source and (
                old is None or old["source"] != unit.source
            )
            # A local attribution differing from the last accepted source is
            # independent of the game's speaker. Never rewrite project mappings.
            manual = (last is not None and reviewed.get(unit.key) == "import"
                      and entry["speaker"] != last["speaker"])
            speaker_changed = not manual and entry["speaker"] != unit.speaker and (
                old is None or old["speaker"] != unit.speaker
            )
            order_changed = entry["unit_order"] != unit.order and (
                old is None or old["order"] != unit.order
            )
            source_changed = text_changed or speaker_changed or order_changed
            target_changed = (
                unit.target is not None
                and entry["target_text"] != unit.target
                and (old is None or old["target"] != unit.target)
            )
            if source_changed or target_changed:
                proposed = asdict(unit) | {
                    "source": unit.source if text_changed else entry["source_text"],
                    "speaker": unit.speaker if speaker_changed else entry["speaker"],
                    "order": unit.order if order_changed else entry["unit_order"],
                    "target": unit.target if target_changed else None,
                }
                changes.append(
                    {
                        "key": unit.key,
                        "kind": "source_changed"
                        if source_changed
                        else "target_changed",
                        "incoming": proposed,
                        "current": entry,
                    }
                )
    for key, entry in existing.items():
        if key not in incoming and not (
            not include_reviewed and baseline is not None and key not in previous and reviewed.get(key) == "keep"
        ):
            changes.append(
                {"key": key, "kind": "missing", "incoming": None, "current": entry}
            )
    return changes
