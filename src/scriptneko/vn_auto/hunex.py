"""Detect a Japanese text table by HFA directory entries, independent of title."""
from .model import Binding, Container

ENGINE = "HuneX"
PLUGIN_IDS = ("vn_hunex",)
_JAPANESE = "script_text_ja.ctd"
_TABLES = frozenset(f"script_text_{code}.ctd" for code in ("ja", "en", "zc", "zt"))


def interested(path):
    return path.casefold().endswith(".hfa")


def candidates(path, header, paths):
    # Only the small four-language text archive. Larger media archives are
    # outside this variant and must not consume the text trial budget.
    if not interested(path) or not header.startswith(b"HUNEXGGEFA10\x04\0\0\0") or len(header) < 528:
        return ()
    names = {header[pos:pos + 96].split(b"\0", 1)[0] for pos in range(16, 528, 128)}
    if names != {name.encode() for name in _TABLES}:
        return ()
    return (Container("vn_hunex:hfa", {"variant": "hfa-1.0-opaque-v1", "name_encoding": "utf-8"}),)


def member_candidate(path, member):
    return interested(path) and member == _JAPANESE


def binding(path, member, data, names):
    if member_candidate(path, member) and names == _TABLES and data.startswith(b"LenZuCompressor\0"):
        return Binding("dialogue", "vn_hunex:ctd", {"variant": "lenzu-ctd-crlf-v1", "source_language": "ja"})
    return None
