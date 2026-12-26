# SPDX-License-Identifier: GPL-3.0-only
"""Neko Latin Bridge v1. A fixed contract shared by SCR and the companion font."""

LETTERS = "ąćęłńóśźżĄĆĘŁŃÓŚŹŻçğıöşüÇĞİÖŞÜâîûÂÎÛ"
FIRST = 0xE200
GLYPH_MAP = "neko-latin-pl-tr-v1"
SLOTS = "".join(chr(FIRST + i) for i in range(len(LETTERS)))
_STORE = str.maketrans(LETTERS, SLOTS)
_RESTORE = str.maketrans(SLOTS, LETTERS)


def store(text):
    """Translate only the listed letters. Never accept literal reserved characters."""
    if any(slot in text for slot in SLOTS):
        raise ValueError("Text contains a reserved Neko Latin Bridge slot")
    return text.translate(_STORE)


def restore(text):
    return text.translate(_RESTORE)
