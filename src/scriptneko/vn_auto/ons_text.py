"""Static evidence for a single plain ONScripter 0.txt and sibling art."""

import re

from . import ons
from .model import Binding, Container

ENGINE = "ONScripter (plain text)"
PLUGIN_IDS = ("vn_ons_english", "vn_ponscripter")

_DEFINE = re.compile(rb"(?mi)^[ \t]*\*define[ \t]*\r?$")
_GAME = re.compile(rb"(?mi)^[ \t]*game[ \t]*\r?$")
_START = re.compile(rb"(?mi)^[ \t]*\*start[ \t]*\r?$")
_LITERAL = re.compile(rb"(?m)^[ \t]*\x60[ \t]*[^ \t\r\n@\\/]")
_FLOW = re.compile(rb"(?mi)^[ \t]*go(?:to|sub)[ \t]+\*[A-Za-z0-9_]+[ \t]*\r?$")
_LABEL = re.compile(rb"(?mi)^[ \t]*\*[A-Za-z0-9_]+[ \t]*\r?$")
_OTHER_SCRIPTS = ("00.txt", "0.utf", "00.utf", "0.utf.txt", "00.utf.txt", "pscript.dat",
                  "nscript.dat", "nscr_sec.dat", "nscript.___")


def marker(path: str) -> bool:
    parts = path.casefold().split("/")
    return parts[-1] == "0.txt" and "originals" not in parts[:-1]


def interested(path: str) -> bool:
    return marker(path) or (path.casefold().endswith((".nsa", ".sar")) and ons.interested(path)
                            and "originals" not in path.casefold().split("/")[:-1])


def candidates(path: str, header: bytes, paths: frozenset[str]) -> tuple[Container, ...]:
    if not interested(path):
        return ()
    prefix = path.casefold().rpartition("/")[0]
    directory = prefix + "/" if prefix else ""
    if directory + "0.txt" not in paths or any(directory + name in paths for name in _OTHER_SCRIPTS):
        return ()
    if not marker(path):
        return ons.candidates(path, header, paths)
    # ONS can concatenate numbered scripts. A partial script group or a
    # competing entry point cannot establish a single native text source.
    if any(directory + f"{n:02}.txt" in paths or directory + f"{n}.txt" in paths for n in range(1, 100)):
        return ()
    if b"\0" in header:
        return ()
    # Long script prologues can place the definition beyond the probe window.
    # The complete marker sequence is still mandatory in binding and parse.
    if not _DEFINE.search(header) and not (
        len(header) == 65536 and directory + "arc.nsa" in paths
        and _LABEL.search(header) and _FLOW.search(header)
    ):
        return ()
    return (Container("vn_ponscripter:loose", {"member_name": path.rsplit("/", 1)[-1]}),)


def member_candidate(path: str, member: str) -> bool:
    if marker(path):
        return member == path.rsplit("/", 1)[-1]
    return interested(path) and ons.member_candidate(path, member)


def binding(path: str, member: str, data: bytes, names: frozenset[str]) -> Binding | None:
    if not member_candidate(path, member):
        return None
    if not marker(path):
        return ons.binding(path, member, data, names)
    if not 0 < len(data) <= 4 * 1024**2 or b"\0" in data:
        return None
    define, game, start = _DEFINE.search(data), _GAME.search(data), _START.search(data)
    if not (define and game and start and define.start() < game.start() < start.start()
            and _LITERAL.search(data, start.end())):
        return None
    # The adapter verifies CP932 round-trip, syntax, controls and each span.
    # A backtick marks text, not its natural language or speaker.
    return Binding("dialogue", "vn_ons_english:plain-story",
                   {"variant": "ons-backtick-cp932-v1", "encoding": "cp932"})
