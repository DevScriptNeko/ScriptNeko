"""Pure, reviewable import decisions; no filesystem or database dependencies."""

from dataclasses import asdict


def import_changes(units, entries, baseline=None):
    existing = {entry["unit_id"]: entry for entry in entries}
    incoming = {unit.key: unit for unit in units}
    previous = {unit["key"]: unit for unit in (baseline or {}).get("units", [])}
    reviewed = (baseline or {}).get("choices", {})
    changes = []
    for unit in units:
        entry = existing.get(unit.key)
        old = previous.get(unit.key)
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
            source_changed = entry["source_text"] != unit.source and (
                old is None or old["source"] != unit.source
            )
            target_changed = (
                unit.target is not None
                and entry["target_text"] != unit.target
                and (old is None or old["target"] != unit.target)
            )
            if source_changed or target_changed:
                proposed = asdict(unit) | {
                    "source": unit.source if source_changed else entry["source_text"],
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
            baseline is not None and key not in previous and reviewed.get(key) == "keep"
        ):
            changes.append(
                {"key": key, "kind": "missing", "incoming": None, "current": entry}
            )
    return changes
