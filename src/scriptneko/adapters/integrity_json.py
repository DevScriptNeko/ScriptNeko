"""Unambiguous JSON for records that authorize file ownership or publication."""
import json


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Ambiguous JSON evidence')
        result[key] = value
    return result


def _constant(_value):
    raise ValueError('Invalid JSON evidence')


def read_evidence(raw):
    """Reject repeated keys at every depth and nonstandard numeric constants.

    Callers still validate their closed schema, size, path and authority.
    Error messages never expose the field, value or private record.
    """
    return json.loads(raw, object_pairs_hook=_object, parse_constant=_constant)
