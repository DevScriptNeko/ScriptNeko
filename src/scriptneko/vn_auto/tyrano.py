"""Narrow, static Tyrano language and packed Electron ASAR evidence.

The public ASAR reader rejects integrity metadata, links and unpacked files.
Only the existing explicit English projection is eligible. The initialization
text is matched as inert bytes, never imported, evaluated or run.
"""

import re
import struct

from .model import Binding, Container

ENGINE = "Tyrano/Electron"
PLUGIN_IDS = ("vn_tyrano_electron",)
METADATA = ("version",)
FIRST = "data/scenario/first.ks"
_MARKERS = frozenset({
    "index.html", "package.json", "tyrano/tyrano.js", "tyrano/tyrano.css",
    "tyrano/plugins/kag/kag.js", "data/system/config.tjs", FIRST,
})
_IMAGES = ("data/bgimage/", "data/fgimage/", "data/image/")
_PNG = b"\x89PNG\r\n\x1a\n"


def interested(path: str) -> bool:
    return path.casefold() == "resources/app.asar"


def candidates(path: str, header: bytes, paths: frozenset[str],
               metadata: dict[str, bytes] | None = None) -> tuple[Container, ...]:
    if not interested(path) or not metadata or metadata.get("version") not in (b"7.1.2", b"7.1.2\n", b"7.1.2\r\n"):
        return ()
    if len(header) < 17 or header[16:17] != b"{" or any(
        p.startswith(("resources/app.asar.unpacked/", "resources/app/")) for p in paths
    ):
        return ()
    framing, header_size, payload, length = struct.unpack_from("<4I", header)
    if (framing != 4 or not 12 <= header_size <= 32 * 1024**2 or length < 2
            or payload != header_size - 4 or header_size != 8 + (length + 3) // 4 * 4):
        return ()
    return (Container("vn_tyrano_electron:asar", {"variant": "asar-packed-electron7-no-integrity-v1"}),)


def english(raw: bytes) -> bool:
    """Prove the language slot from the game's initializer, never its ordinal alone."""
    if not raw or len(raw) > 128 * 1024:
        return False
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        return False
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x60\x85\u2028\u2029\\]|\r(?!\n)|/\*|\*/|"
                 r"(?:@|\[)\s*(?:macro|ignore|html)\b|@iscript\b|\bsf\s*\[", text, re.I):
        return False
    # Keep whole markers and whole assignments. Every slot must appear in
    # the same script block and in the same static country selection chain.
    block, current, assignment_blocks = 0, None, set()
    statements = []
    for physical in text.splitlines():
        line = physical.strip()
        if not line:
            continue
        if line == "[iscript]":
            if current is not None:
                return False
            block += 1
            current = block
        elif line == "[endscript]":
            if current is None:
                return False
            current = None
        elif "[iscript" in line.lower() or "[endscript" in line.lower():
            return False
        elif line.startswith("//"):
            if line.casefold() == "// default to english." and current is not None:
                statements.append("English")
            continue
        if re.search(r"\bfbflang\b", line):
            if current is None:
                # Only simple branch reads are permitted outside script blocks.
                if not re.fullmatch(r"""\[(?:if|elsif) exp=(['"])sf\.fbflang == [0-3]\1\]""", line):
                    return False
                continue
            if not re.fullmatch(r"sf\.fbflang = [0-3];", line):
                return False
            assignment_blocks.add(current)
        if current is not None:
            statements.append(line)
    if current is not None or len(assignment_blocks) != 1 or statements.count("English") != 1:
        return False
    assignments = [i for i, line in enumerate(statements) if line.startswith("sf.fbflang = ")]
    if len(assignments) != 5 or assignments[0] < 2:
        return False
    start = assignments[0] - 2
    selector = re.fullmatch(r'if \(([A-Za-z_$][A-Za-z0-9_$]{0,63}) == "JP"\)', statements[start])
    if not selector:
        return False
    name = selector[1]
    required = [
        f'if ({name} == "JP")', "{", "sf.fbflang = 1;", "}",
        f'else if ({name} == "CN")', "{", "sf.fbflang = 2;", "}",
        f'else if ({name} == "TW" || {name} == "MO" || {name} == "HK")', "{", "sf.fbflang = 3;", "}",
        "else", "{", "sf.fbflang = 0;", "}", "}",
        "English", "else", "{", "sf.fbflang = 0;", "}",
    ]
    return statements[start:start + len(required)] == required


def member_candidate(path: str, member: str) -> bool:
    if not interested(path):
        return False
    name = member.casefold()
    return ((name.startswith("data/scenario/") and name.endswith(".ks"))
            or (name.startswith(_IMAGES) and name.endswith((".png", ".apng"))))


def _animated(data: bytes) -> bool:
    # Check chunk boundaries, not arbitrary compressed bytes. The selected
    # codec then validates the complete layout, CRCs, frames and pixel limits.
    pos = 8
    for _ in range(100000):
        if pos + 12 > len(data):
            break
        kind = data[pos + 4:pos + 8]
        if kind == b"acTL":
            return True
        if kind in (b"IDAT", b"IEND"):
            break
        pos += int.from_bytes(data[pos:pos + 4], "big") + 12
    return False


def markers_present(names: frozenset[str]) -> bool:
    return _MARKERS.issubset(names)


def binding(path: str, member: str, data: bytes, names: frozenset[str],
            metadata: dict[str, bytes] | None = None, english: bool = False) -> Binding | None:
    if english is not True or not markers_present(names) or not member_candidate(path, member):
        return None
    if member.casefold().endswith(".ks"):
        if b"sf.fbflang" not in data or b"\0" in data:
            return None
        # This adapter only emits literal text under an explicit equality to
        # slot zero. Bare, dynamic and alternative-language text stays opaque.
        return Binding("dialogue", "vn_tyrano_electron:ks-terminal-else-english-ui",
                       {"variant": "tyrano5-terminal-duplicate-else-english-ui-v1"})
    if data.startswith(_PNG):
        if _animated(data):
            return Binding("image", "vn_tyrano_electron:apng", {"variant": "apng8-rgba-native-rectangles-v1"})
        return Binding("image", "vn_tyrano_electron:png", {"format": "png"})
    return None
