"""Original strict snapshot comparison. SPDX-License-Identifier: GPL-3.0-only"""
from collections.abc import Mapping
from dataclasses import fields, is_dataclass


def same(first, second, depth=0):
    if depth > 128 or type(first) is not type(second):
        return False
    if is_dataclass(second):
        return all(same(getattr(first, field.name, None), getattr(second, field.name), depth + 1) for field in fields(second))
    if isinstance(second, Mapping):
        return set(first) == set(second) and all(same(first[key], second[key], depth + 1) for key in second)
    if type(second) is tuple:
        return len(first) == len(second) and all(same(a, b, depth + 1) for a, b in zip(first, second))
    return first == second
