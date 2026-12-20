# SPDX-License-Identifier: GPL-3.0-only
"""Small adapter helpers for independently qualified OneShot desktop resources."""

from dataclasses import fields, is_dataclass
from collections.abc import Mapping

from scriptneko.sdk import FormatError


def fail(code, message):
    raise FormatError(code, message)


def mapping(value, largest):
    if not isinstance(value, Mapping) or len(value) > largest:
        fail("mapping", "Expected a bounded text edit mapping")
    result = dict(value.items())
    if len(result) != len(value) or any(type(key) is not str for key in result):
        fail("mapping", "OneShot edit mapping identity is malformed")
    return result


def same(left, right):
    if type(left) is not type(right):
        return False
    if is_dataclass(right):
        return all(
            same(getattr(left, f.name), getattr(right, f.name)) for f in fields(right)
        )
    if type(right) is tuple:
        return len(left) == len(right) and all(same(a, b) for a, b in zip(left, right))
    return left == right
