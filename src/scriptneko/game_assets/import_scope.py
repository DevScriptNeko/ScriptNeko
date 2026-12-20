"""Canonical editable native import scope; originals always remain complete."""
from .contracts import GameAssetError

ALL_IMPORT_KINDS = ('dialogue', 'image')


def validate_import_kinds(value):
    """Validate the public list and return an immutable canonical selection."""
    if (type(value) is not list or not value or len(value) > len(ALL_IMPORT_KINDS)
            or any(type(kind) is not str or kind not in ALL_IMPORT_KINDS for kind in value)
            or value != [kind for kind in ALL_IMPORT_KINDS if kind in value]):
        raise GameAssetError('import_kinds', 'Select dialogue, image, or both in canonical order')
    return tuple(value)


def selected_import_kinds(value):
    """SDK option: omission selects both; explicit empty/invalid scopes fail."""
    return ALL_IMPORT_KINDS if value is None else validate_import_kinds(value)


def native_import_kinds(intent):
    """Durable records always contain an explicit, validated frozen scope."""
    if type(intent) is not dict or 'import_kinds' not in intent:
        raise GameAssetError('lineage', 'Native import is missing its frozen import scope')
    return validate_import_kinds(intent['import_kinds'])
