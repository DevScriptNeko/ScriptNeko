"""Original bounded input capture. SPDX-License-Identifier: GPL-3.0-only

Capture caller mappings before validation/I/O callbacks. Never revisit their
items/get/iteration after typed local values have been validated.
"""
from collections.abc import Mapping
import math
from types import MappingProxyType


def mapping(value, maximum=100000):
    if not isinstance(value, Mapping):
        raise ValueError("Expected a bounded mapping")
    result = {}
    for key, item in value.items():
        if type(key) is not str or key in result or len(result) >= maximum:
            raise ValueError("Mapping has invalid/duplicate keys or exceeds its limit")
        result[key] = item
    return result


def configuration(value):
    remaining = [16384]
    def freeze(item, depth=0):
        remaining[0] -= 1
        if depth > 16 or remaining[0] < 0:
            raise ValueError("Configuration nesting/size exceeds its bound")
        if isinstance(item, Mapping):
            return MappingProxyType({key: freeze(child, depth+1) for key, child in mapping(item, 256).items()})
        if type(item) in (list, tuple):
            if len(item) > 4096:
                raise ValueError("Configuration sequence exceeds its bound")
            return tuple(freeze(child, depth+1) for child in item)
        if type(item) is str and len(item) <= 8192:
            return item
        if type(item) in (int, bool, type(None)):
            return item
        if type(item) is float and math.isfinite(item):
            return item
        raise ValueError("Configuration contains unsupported mutable/unbounded values")
    return freeze(value)
