# SPDX-License-Identifier: GPL-3.0-only
"""Original local bounded capture and strict native snapshot comparison."""
from collections.abc import Mapping
from dataclasses import fields, is_dataclass


def mapping(value, maximum=50000):
    if not isinstance(value, Mapping):
        raise ValueError('Expected a bounded mapping')
    result = {}
    for key, item in value.items():
        if type(key) is not str or key in result or len(result) >= maximum:
            raise ValueError('Invalid or excessive mapping keys')
        result[key] = item
    return result


def configuration(value):
    result = mapping(value, 16)
    if any(type(v) is not str or len(v) > 1024 for v in result.values()):
        raise ValueError('Expected an explicit flat immutable native configuration')
    return result


def same(first, second, depth=0):
    if depth > 128 or type(first) is not type(second):
        return False
    if is_dataclass(second):
        return all(same(getattr(first, f.name, None), getattr(second, f.name), depth + 1) for f in fields(second))
    if isinstance(second, Mapping):
        return set(first) == set(second) and all(same(first[k], second[k], depth + 1) for k in second)
    if type(second) is tuple:
        return len(first) == len(second) and all(same(a, b, depth + 1) for a, b in zip(first, second))
    return first == second
