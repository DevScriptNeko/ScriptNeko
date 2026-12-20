# SPDX-License-Identifier: GPL-3.0-only
"""Preserve NEQ outcomes for native keyboard strings sharing comparison slots."""
from unicodedata import normalize


def identity(value):
    return normalize('NFKC', normalize('NFKC', value).casefold())


def mismatch(assigned, compared):
    """Return a distinct producer/comparator pair which has collapsed, if any."""
    seen = {slot: identity(value) for slot, value in assigned.items()}
    for comparator in compared:
        for producer, value in seen.items():
            if producer != comparator and seen[comparator] == value:
                return producer, comparator
    return None
