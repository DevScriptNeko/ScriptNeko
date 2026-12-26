#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Build Neko Kana Bridge from two local OFL fonts. No game files or installation.

Example: python -B tools/build_rugp_jp_font.py Inter-Regular.ttf output-dir
         --japanese-donor SourceHanSansJP-Normal.otf
The output is a CID-keyed OpenType CFF font. Keep OFL.txt and NOTICE.txt with it.
"""

import argparse
from io import BytesIO
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.build_rugp_font import (
    LETTERS_SHA, LICENSE_SHA, SENTENCES, SIZES, SOURCE_SHA, _digest, _mask, _require,
)

JP_SHA = "4b94e1c271c1277b865ced9a88f7aea43ebe549ed6a324c2150a5a18f031c7a1"
FAMILY = "Neko Kana Bridge"
POSTSCRIPT = "NekoKanaBridge-Regular"
FONT_FILE = POSTSCRIPT + ".otf"
SAMPLES = {**SENTENCES, "ja": "今日は晴れです。ひらがな、カタカナと漢字を読みます。"}
KANA = "".join(chr(i) for a, b in ((0x3041, 0x3094), (0x30a1, 0x30f7), (0xff61, 0xffa0))
               for i in range(a, b))
CP932 = 1 << 17
MODIFICATION = (
    "ScriptNeko renamed Source Han Sans JP Normal 2.001 to Neko Kana Bridge Regular, "
    "added the missing Polish and Turkish outlines from Inter Regular 3.019 scaled "
    "to the Japanese font's em, and assigned 36 private Unicode aliases U+E200 "
    "through U+E223. The original Japanese character mappings remain in place."
)


def _maps(font):
    return {(t.platformID, t.platEncID, t.format): t.cmap for t in font["cmap"].tables
            if t.isUnicode() and t.format in (4, 12)}


def _rename(font, copyright_line):
    names = font["name"]
    for key, value in {
        0: copyright_line, 1: FAMILY, 2: "Regular", 3: "2.001;NekoKanaBridge-v1;" + POSTSCRIPT,
        4: FAMILY + " Regular", 5: "Version 2.001;NekoKanaBridge-v1", 6: POSTSCRIPT,
        10: MODIFICATION, 16: FAMILY, 17: "Regular", 18: FAMILY,
    }.items():
        names.removeNames(nameID=key)
        for language in (0x409, 0x411):
            names.setName(value, key, 3, 1, language)
    cff = font["CFF "].cff
    cff.fontNames[0] = POSTSCRIPT
    top = cff.topDictIndex[0]
    top.FullName = FAMILY + " Regular"
    top.FamilyName = FAMILY
    top.Weight = "Regular"
    top.Notice += " Copyright 2020 The Inter Project Authors (https://github.com/rsms/inter)."
    for fd in top.FDArray:
        fd.FontName = POSTSCRIPT + "-" + fd.FontName.rsplit("-", 1)[-1]
    if "DSIG" in font:
        del font["DSIG"]


def _append(font, inter, missing):
    from fontTools.misc.roundTools import otRound
    from fontTools.pens.t2CharStringPen import T2CharStringPen
    from fontTools.pens.transformPen import TransformPen

    cff = font["CFF "].cff
    top = cff.topDictIndex[0]
    charstrings = top.CharStrings
    order = font.getGlyphOrder()
    _require(order is top.charset, "Unexpected fontTools CFF charset representation")
    # The donor uses sparse Identity CIDs almost up to the 16-bit ceiling.
    # Allocate unused CIDs, but append GIDs to keep existing glyph references.
    cids = (f"cid{i:05d}" for i in range(1, top.CIDCount) if f"cid{i:05d}" not in charstrings.charStrings)
    glyphs = inter.getGlyphSet()
    scale = font["head"].unitsPerEm / inter["head"].unitsPerEm
    fd = top.FDSelect[font.getGlyphID(font.getBestCmap()[ord("A")])]
    private = top.FDArray[fd].Private
    horizontal, vertical = font["hmtx"].metrics, font["vmtx"].metrics
    added = {}
    for char in missing:
        donor = inter.getBestCmap()[ord(char)]
        width = otRound(glyphs[donor].width * scale)
        encoded_width = None if width == private.defaultWidthX else width - private.nominalWidthX
        pen = T2CharStringPen(encoded_width, glyphs)
        glyphs[donor].draw(TransformPen(pen, (scale, 0, 0, scale, 0, 0)))
        # Composite TrueType glyphs are decomposed into scaled cubic outlines.
        string = pen.getCharString(private=private, globalSubrs=cff.GlobalSubrs)
        x_min, _, _, y_max = string.calcBounds(None)
        name = next(cids)
        added[ord(char)] = name
        charstrings.charStrings[name] = len(order)
        charstrings.charStringsIndex.append(string)
        top.FDSelect.append(fd)
        order.append(name)
        horizontal[name] = width, otRound(x_min)
        vertical[name] = font["head"].unitsPerEm, font["VORG"].defaultVertOriginY - otRound(y_max)
    font.setGlyphOrder(order)
    font["maxp"].numGlyphs = len(order)
    return added


def _combine(japanese, western, latin):
    from fontTools.ttLib import TTFont

    with TTFont(BytesIO(japanese), recalcTimestamp=False) as font, TTFont(BytesIO(western)) as inter:
        for donor in (font, inter):
            _require("SIL Open Font License, Version 1.1" in donor["name"].getDebugName(13), "Missing OFL")
        notice = "\n".join(f["name"].getDebugName(0) for f in (font, inter))
        maps = _maps(font)
        _require(len(maps) == 4, "Unexpected Japanese cmap count")
        for cmap in maps.values():
            _require(all(ord(c) not in cmap for c in latin.SLOTS), "Reserved CP932 alias collision")
            _require(all(ord(c) in cmap for c in KANA + SAMPLES["ja"]), "Incomplete Japanese donor")
        missing = "".join(c for c in latin.LETTERS if ord(c) not in font.getBestCmap())
        _require(len(missing) == 20, "Unexpected Latin coverage")
        added = _append(font, inter, missing)
        for cmap in maps.values():
            cmap.update(added)
            for c, s in zip(latin.LETTERS, latin.SLOTS, strict=True):
                cmap[ord(s)] = cmap[ord(c)]
        # Require the Japanese code page in the actual donor, never advertise
        # Shift-JIS on a Latin-only font.
        _require(font["OS/2"].ulCodePageRange1 & CP932, "Donor is missing the Windows 932 flag")
        _rename(font, notice)
        data = BytesIO()
        font.save(data)
        return data.getvalue(), notice, missing


def _verify(japanese, data, missing, latin):
    import fontTools
    from fontTools.ttLib import TTFont
    import PIL
    from PIL import features, ImageFont

    mappings = []
    with TTFont(BytesIO(japanese)) as old, TTFont(BytesIO(data), checkChecksums=2) as new:
        _require(new["OS/2"].ulCodePageRange1 & CP932, "Missing CP932 code page")
        before, after = _maps(old), _maps(new)
        _require(before.keys() == after.keys(), "Unicode cmap set changed")
        previous = old.getGlyphOrder()
        _require(new.getGlyphOrder()[:len(previous)] == previous, "Japanese GIDs changed")
        for tag in ("hmtx", "vmtx"):
            _require(all(new[tag].metrics[name] == old[tag].metrics[name] for name in previous),
                     "Existing glyph metrics changed")
        for key, cmap in before.items():
            current = after[key]
            _require(all(current.get(code) == glyph for code, glyph in cmap.items()), "Lost Japanese mappings")
            _require(len(current) == len(cmap) + len(missing) + len(latin.SLOTS), "Unexpected cmap growth")
            _require(all(current[ord(c)] == current[ord(s)] for c, s in zip(latin.LETTERS, latin.SLOTS)),
                     "Mismatched aliases")
        for c, s in zip(latin.LETTERS, latin.SLOTS, strict=True):
            pair = latin.store(c).encode("cp932")
            _require(len(pair) == 2 and pair.decode("cp932") == s and latin.restore(s) == c,
                     "CP932 mapping failed")
            mappings.append(dict(letter=c, slot=f"U+{ord(s):04X}", cp932=pair.hex().upper(),
                                 glyph_id=new.getGlyphID(new.getBestCmap()[ord(s)])))
        _require(len({item["glyph_id"] for item in mappings}) == 36, "Repeated Latin glyphs")
        _require(new["CFF "].cff.fontNames == [POSTSCRIPT], "CFF name mismatch")
        _require(new["name"].getDebugName(6) == POSTSCRIPT, "PostScript name mismatch")
    raster = []
    for px in SIZES:
        old = ImageFont.truetype(BytesIO(japanese), px, layout_engine=ImageFont.Layout.BASIC)
        bridge = ImageFont.truetype(BytesIO(data), px, layout_engine=ImageFont.Layout.BASIC)
        _require(bridge.getname() == (FAMILY, "Regular"), "FreeType family mismatch")
        absent = _mask(bridge, "\U0010ffff")
        for text in (*latin.LETTERS, *SAMPLES.values(), *KANA):
            decoded = latin.store(text).encode("cp932").decode("cp932")
            _require(latin.restore(decoded) == text, "Lost text through CP932")
            expected = _mask(bridge, text)
            _require(any(expected[3]) and expected != absent, "Missing glyph")
            _require(_mask(bridge, decoded) == expected, "Alias raster mismatch")
            if text == SAMPLES["ja"] or text in KANA:
                _require(_mask(old, text) == expected, "Japanese donor raster mismatch")
        raster.append(dict(px=px, matched_letters=len(latin.LETTERS), matched_kana=len(KANA),
                           matched_sentences=len(SAMPLES), sentence_mask_sha256={
                               lang: _digest(_mask(bridge, text)[3]) for lang, text in SAMPLES.items()}))
    return dict(font=FONT_FILE, family=FAMILY, font_sha256=_digest(data), donor_sha256=JP_SHA,
                inter_sha256=SOURCE_SHA, license="OFL-1.1", mapping=latin.GLYPH_MAP, mapped_letters=mappings,
                imported_from_inter=missing, original_glyphs=len(previous), cp932_bit=True,
                unicode_subtables_checked=len(before), fonttools=fontTools.__version__,
                pillow=PIL.__version__, freetype=features.version("freetype2"), layout="BASIC",
                sentences=SAMPLES, raster=raster, game_runtime_tested=False)


def build(donor, japanese_donor, output):
    from plugins.vn_rugp import latin

    _require(_digest(latin.LETTERS.encode()) == LETTERS_SHA and latin.FIRST == 0xE200
             and latin.SLOTS == "".join(map(chr, range(0xE200, 0xE224))), "Wrong Latin Bridge v1 mapping")
    _require(donor.stat().st_size == 310252 and japanese_donor.stat().st_size == 4662352, "Wrong donor sizes")
    western, japanese = donor.read_bytes(), japanese_donor.read_bytes()
    _require(_digest(western) == SOURCE_SHA and _digest(japanese) == JP_SHA, "Wrong font versions")
    license_text = (ROOT / "appearance/neko/Inter-LICENSE.txt").read_text(encoding="utf-8")
    _require(_digest(license_text.encode()) == LICENSE_SHA, "Unexpected license template")
    data, copyright_line, missing = _combine(japanese, western, latin)
    report = _verify(japanese, data, missing, latin)
    notice = copyright_line + "\n" + license_text.partition("\n")[2]
    changes = (FAMILY + " Regular\n\n" + MODIFICATION + "\n\n" + copyright_line
               + "\nDistributed under SIL Open Font License 1.1. See OFL.txt.\n")
    products = {FONT_FILE: data, "OFL.txt": notice.encode(), "NOTICE.txt": changes.encode()}
    report["notice_sha256"] = {name: _digest(buf) for name, buf in products.items() if name.endswith(".txt")}
    products["verification.json"] = (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode()
    output.mkdir(parents=True, exist_ok=True)
    for name in products:
        path = output / name
        if path.exists() or path.is_symlink():
            raise FileExistsError(path)
    for name, buf in products.items():
        with (output / name).open("xb") as stream:
            stream.write(buf)
        _require((output / name).read_bytes() == buf, f"Failed to verify saved {name}")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("donor", type=Path, help="Local Inter-Regular.ttf version 3.019")
    parser.add_argument("output", type=Path, help="Destination for OTF, license, notice and checks")
    parser.add_argument("--japanese-donor", type=Path, required=True, help="Source Han Sans JP Normal 2.001")
    args = parser.parse_args()
    report = build(args.donor, args.japanese_donor, args.output)
    print(report["font"], report["font_sha256"])


if __name__ == "__main__":
    main()
