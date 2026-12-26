#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Build and verify the optional OFL Neko Latin Bridge font entirely offline.

Run with Python, fontTools and Pillow. Supply the original Inter Regular 3.019
TTF and a separate output directory. This tool neither installs fonts nor reads
game data. Keep the generated OFL notice with the derived font.
"""

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
SOURCE_SHA = "3127f0b873387ee37e2040135a06e9e9c05030f509eb63689529becf28b50384"
LICENSE_SHA = "262481e844521b326f5ecd053e59b98c8b2da78c8ee1bdbb6e8174305e54935a"
LETTERS_SHA = "d728f60dc9087f32417370ece4fff8a2a8a51a4c09a7c6bd7ce88f0f34783e0d"
FAMILY = "Neko Latin Bridge"
POSTSCRIPT = "NekoLatinBridge-Regular"
FONT_FILE = POSTSCRIPT + ".ttf"
SIZES = (16, 24, 32, 48)
SENTENCES = {
    "pl": "Zażółć gęślą jaźń, proszę.",
    "tr": "İğne oyası güzel, çiçekler ışıl ışıl.",
}
MODIFICATION = (
    "ScriptNeko renamed Inter Regular 3.019 to Neko Latin Bridge Regular and added "
    "36 Unicode aliases (U+E200 through U+E223) for Polish and Turkish letters. "
    "The original outlines and Unicode mappings are unchanged."
)


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _digest(data):
    return sha256(data).hexdigest()


def _maps(font):
    return {(table.platformID, table.platEncID, table.format): table.cmap
            for table in font["cmap"].tables if table.isUnicode()}


def _renamed(source, letters, slots):
    from fontTools.ttLib import TTFont

    with TTFont(BytesIO(source), recalcTimestamp=False) as font:
        names = font["name"]
        copyright_line = names.getDebugName(0)
        _require("SIL Open Font License, Version 1.1" in names.getDebugName(13), "Missing donor OFL notice")
        _require(names.getDebugName(5).startswith("Version 3.019"), "Unexpected donor version")
        # Check all subtables before mutation. Some cmap objects share a dict.
        maps = _maps(font)
        _require(len(maps) == 4, "Unexpected donor cmap count")
        for cmap in maps.values():
            _require(not (cmap.keys() & set(map(ord, slots))), "Reserved character already in use")
            _require(all(cmap.get(ord(c)) not in (None, ".notdef") for c in letters), "Missing donor glyph")
        for cmap in maps.values():
            cmap.update({ord(p): cmap[ord(c)] for c, p in zip(letters, slots, strict=True)})
        for name_id, value in {
            1: FAMILY, 2: "Regular", 3: "3.019;NekoLatinBridge-v1;" + POSTSCRIPT,
            4: FAMILY + " Regular", 5: "Version 3.019;NekoLatinBridge-v1", 6: POSTSCRIPT,
            10: MODIFICATION, 16: FAMILY, 17: "Regular", 18: FAMILY,
        }.items():
            names.removeNames(nameID=name_id)
            names.setName(value, name_id, 3, 1, 0x409)
        buf = BytesIO()
        font.save(buf)
        return buf.getvalue(), copyright_line


def _mask(font, text):
    mask, offset = font.getmask2(text, mode="L")
    return mask.size, offset, font.getlength(text), bytes(mask)


def _verify(source, built, latin):
    import fontTools
    from fontTools.ttLib import TTFont
    import PIL
    from PIL import ImageFont, features

    letters, slots = latin.LETTERS, latin.SLOTS
    with TTFont(BytesIO(source)) as old, TTFont(BytesIO(built), checkChecksums=2) as new:
        before, after = _maps(old), _maps(new)
        _require(before.keys() == after.keys(), "Unicode cmap set changed")
        for key, cmap in before.items():
            aliases = {ord(s): cmap[ord(c)] for c, s in zip(letters, slots, strict=True)}
            _require(after[key] == cmap | aliases, "Unexpected changes to Unicode mappings")
        for tag in old.reader.keys():
            if tag not in ("head", "name", "cmap"):
                _require(old.reader[tag] == new.reader[tag], f"Unexpected changes to {tag}")
        for name_id in (0, 7, 13, 14):
            _require(new["name"].getDebugName(name_id) == old["name"].getDebugName(name_id),
                     "Copyright, trademark or license metadata changed")
        _require(new["name"].getDebugName(6) == POSTSCRIPT, "Incorrect PostScript name")
        best = new.getBestCmap()
        mappings = []
        for c, s in zip(letters, slots, strict=True):
            pair = latin.store(c).encode("cp932")
            _require(len(pair) == 2 and pair.decode("cp932") == s and latin.restore(s) == c,
                     "CP932 mapping failed")
            mappings.append(dict(letter=c, slot=f"U+{ord(s):04X}", cp932=pair.hex().upper(),
                                 glyph_id=new.getGlyphID(best[ord(s)])))
        _require(len({item["cp932"] for item in mappings}) == len(letters), "Duplicate byte pairs")
        _require(len({item["glyph_id"] for item in mappings}) == len(letters), "Duplicate donor glyphs")

    raster = []
    for px in SIZES:
        donor = ImageFont.truetype(BytesIO(source), px, layout_engine=ImageFont.Layout.BASIC)
        bridge = ImageFont.truetype(BytesIO(built), px, layout_engine=ImageFont.Layout.BASIC)
        _require(bridge.getname() == (FAMILY, "Regular"), "FreeType family name mismatch")
        missing = _mask(donor, "\U0010ffff")
        for text in (*letters, *SENTENCES.values()):
            stored = latin.store(text).encode("cp932")
            decoded = stored.decode("cp932")
            _require(latin.restore(decoded) == text, "Lost text in CP932 round trip")
            original = _mask(donor, text)
            _require(original != missing and any(original[3]), "Missing or empty donor raster")
            _require(original == _mask(bridge, text) == _mask(bridge, decoded),
                     f"Raster, origin or advance mismatch at {px}px")
        raster.append(dict(px=px, matched_letters=len(letters), matched_sentences=len(SENTENCES),
                           sentence_mask_sha256={lang: _digest(_mask(donor, text)[3])
                                                 for lang, text in SENTENCES.items()}))
    return dict(font=FONT_FILE, family=FAMILY, donor_sha256=_digest(source), font_sha256=_digest(built),
                license="OFL-1.1", mapping=latin.GLYPH_MAP, mapped_letters=mappings,
                unicode_subtables_checked=len(before), fonttools=fontTools.__version__,
                pillow=PIL.__version__, freetype=features.version("freetype2"), layout="BASIC",
                sentences=SENTENCES, raster=raster, game_runtime_tested=False)


def build(donor, output):
    sys.path.insert(0, str(ROOT))
    from plugins.vn_rugp import latin

    _require(_digest(latin.LETTERS.encode()) == LETTERS_SHA and latin.FIRST == 0xE200
             and latin.SLOTS == "".join(map(chr, range(0xE200, 0xE224))),
             "Unexpected Latin Bridge v1 character order")
    _require(donor.stat().st_size == 310252, "Unexpected donor size")
    source = donor.read_bytes()
    _require(_digest(source) == SOURCE_SHA, "Expected the original Inter Regular 3.019 TTF")
    license_text = (ROOT / "appearance/neko/Inter-LICENSE.txt").read_text(encoding="utf-8")
    _require(_digest(license_text.encode()) == LICENSE_SHA, "Unexpected license template")
    built, copyright_line = _renamed(source, latin.LETTERS, latin.SLOTS)
    report = _verify(source, built, latin)
    # Use the TTF copyright, not the copyright of the separate webfont.
    notice = copyright_line + "\n" + license_text.partition("\n")[2]
    changes = (FAMILY + " Regular\n\n" + MODIFICATION + "\n\n" + copyright_line
               + "\nDistributed under SIL Open Font License 1.1. See OFL.txt.\n")
    products = {FONT_FILE: built, "OFL.txt": notice.encode(), "NOTICE.txt": changes.encode()}
    report["notice_sha256"] = {name: _digest(data) for name, data in products.items() if name.endswith(".txt")}
    products["verification.json"] = (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode()
    output.mkdir(parents=True, exist_ok=True)
    for name in products:
        path = output / name
        if path.exists() or path.is_symlink():
            raise FileExistsError(path)
    for name, data in products.items():
        with (output / name).open("xb") as stream:
            stream.write(data)
        _require((output / name).read_bytes() == data, f"Failed to verify saved {name}")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("donor", type=Path, help="Local Inter-Regular.ttf version 3.019")
    parser.add_argument("output", type=Path, help="Destination for TTF, license, notice and checks")
    args = parser.parse_args()
    report = build(args.donor, args.output)
    print(report["font"], report["font_sha256"])


if __name__ == "__main__":
    main()
