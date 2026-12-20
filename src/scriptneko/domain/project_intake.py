"""Canonical source selection and the public subset of private import evidence."""

import re
from scriptneko.languages import locale
from scriptneko.text import unicode_text

IMPORT_KINDS = ("dialogue", "image")
LEGACY_RECEIPT_FIELDS = frozenset({"upload_id", "sha256", "name", "actor_id"})
RECEIPT_FIELDS = LEGACY_RECEIPT_FIELDS | {"version", "import_kinds", "graphics_count", "dialogue_count",
                                         "source_locale", "target_locale"}


def import_kinds(value):
    if (not isinstance(value, list) or not value or len(value) > len(IMPORT_KINDS)
            or any(type(kind) is not str or kind not in IMPORT_KINDS for kind in value)
            or len(set(value)) != len(value)
            or value != [kind for kind in IMPORT_KINDS if kind in value]):
        raise ValueError("import_kinds must be a nonempty unique selection in dialogue, image order")
    return list(value)


def source_import_summary(metadata):
    receipt = metadata.get("_archive_import")
    if not valid_source_import_receipt(receipt):
        return {}
    if set(receipt) == LEGACY_RECEIPT_FIELDS:
        # Historical ordinary imports published sources but never registered
        # graphics in the graphics module. This projection must not add assets.
        return {"import_kinds": ["dialogue"], "graphics_count": 0}
    return {key: receipt[key] for key in ("import_kinds", "graphics_count", "dialogue_count")}


def valid_source_import_receipt(receipt):
    """The same closed evidence contract for replay, backup and migration."""
    if not isinstance(receipt, dict) or set(receipt) not in (LEGACY_RECEIPT_FIELDS, RECEIPT_FIELDS):
        return False
    if any(not isinstance(receipt[key], str) or not re.fullmatch(pattern, receipt[key])
           for key, pattern in (("upload_id", "[a-f0-9]{32}"), ("sha256", "[a-f0-9]{64}"))):
        return False
    if (type(receipt["actor_id"]) is not int or receipt["actor_id"] <= 0
            or not unicode_text(receipt["name"]) or not receipt["name"].strip() or len(receipt["name"]) > 200):
        return False
    if set(receipt) == LEGACY_RECEIPT_FIELDS:
        return True
    try:
        selected = import_kinds(receipt["import_kinds"])
        if (type(receipt["version"]) is not int or receipt["version"] != 2
                or any(type(receipt[key]) is not int or not 0 <= receipt[key] <= 5000
                       for key in ("graphics_count", "dialogue_count"))
                or receipt["graphics_count"] + receipt["dialogue_count"] > 5000
                or receipt["graphics_count"] and "image" not in selected
                or receipt["dialogue_count"] and "dialogue" not in selected):
            return False
        return all(locale(receipt[key]) == receipt[key] for key in ("source_locale", "target_locale"))
    except (ValueError, TypeError):
        return False


def source_import_graphics_only(metadata):
    summary = source_import_summary(metadata)
    return summary.get("dialogue_count") == 0 and summary.get("graphics_count", 0) > 0
