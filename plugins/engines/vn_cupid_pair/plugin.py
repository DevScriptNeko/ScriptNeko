# SPDX-License-Identifier: GPL-3.0-only
"""Steam 4245590. Bounded MEMFS pair, RZ payload, TAT lines and RTEX tag 2."""

import os
import struct
import zlib
import unicodedata
from .reviewed import ReviewedTat
from collections.abc import Mapping
from contextlib import contextmanager
from hashlib import sha256
from scriptneko.sdk import (
    Document,
    Unit,
    FormatError,
    GameAssetError,
    ArchiveIndex,
    ArchiveMember,
    ImageDocument,
    ImageFrame,
    decode_png_rgba,
    encode_rgba_png,
)

OWNER = "vn_cupid_pair"
BANKS = {
    "fsroot/common/script": (
        "6c833eacc3bf96ffdede8c6fab59672d8f4a4326e738c568ad423189094f1bb6",
        [[0, 1], [3, 31], [33, 77], [79, 125], [127, 140], [142, 144], [146, 152]],
    ),
    "fsroot/spec_win/image/scenario/chara": (
        "bb2388eb3217ae4e78d19d1d2694f5c65675dcbbf4f5ca744d6fa06e4df105e9",
        [
            [0, 0],
            [2, 4],
            [6, 6],
            [11, 14],
            [18, 22],
            [25, 25],
            [27, 29],
            [31, 32],
            [35, 39],
            [42, 42],
            [46, 46],
            [48, 48],
            [50, 50],
            [52, 53],
            [56, 56],
            [58, 58],
            [60, 64],
            [66, 68],
            [70, 72],
            [74, 74],
            [76, 76],
            [80, 80],
            [82, 85],
            [87, 87],
            [91, 95],
            [97, 99],
            [102, 102],
            [104, 106],
            [108, 108],
            [111, 119],
            [121, 121],
            [125, 125],
            [127, 127],
            [130, 133],
            [135, 136],
            [138, 142],
            [144, 145],
            [147, 149],
            [151, 151],
            [156, 165],
            [167, 167],
            [169, 169],
            [171, 172],
            [175, 178],
            [182, 182],
            [184, 186],
            [188, 188],
            [191, 192],
            [195, 209],
            [211, 220],
            [222, 225],
            [227, 227],
            [230, 231],
            [233, 233],
            [235, 237],
            [240, 241],
            [245, 247],
            [251, 252],
            [254, 259],
            [263, 263],
            [268, 273],
            [277, 278],
            [281, 281],
            [284, 292],
            [294, 295],
            [300, 301],
            [304, 304],
            [306, 311],
            [313, 315],
            [317, 319],
            [321, 321],
            [325, 326],
            [329, 331],
            [333, 339],
            [341, 342],
            [345, 352],
            [355, 355],
            [357, 357],
            [359, 362],
            [365, 375],
            [377, 383],
            [386, 386],
            [388, 388],
            [391, 395],
            [397, 398],
            [400, 406],
            [408, 411],
            [413, 415],
            [418, 423],
            [425, 435],
            [437, 439],
            [442, 442],
            [444, 452],
            [454, 464],
            [467, 475],
            [477, 477],
            [479, 484],
            [487, 487],
            [489, 490],
            [492, 494],
            [496, 496],
            [498, 501],
            [504, 504],
            [506, 506],
            [508, 510],
            [513, 514],
            [516, 516],
            [518, 521],
            [524, 524],
            [526, 528],
            [530, 531],
            [534, 535],
            [537, 541],
            [543, 543],
            [545, 546],
            [549, 551],
            [556, 558],
            [561, 561],
            [563, 563],
            [566, 571],
            [573, 574],
            [577, 578],
            [580, 581],
            [584, 587],
            [591, 593],
            [595, 596],
            [598, 601],
            [604, 609],
            [611, 613],
            [615, 616],
            [621, 622],
            [625, 627],
            [629, 630],
            [633, 633],
            [635, 635],
            [637, 637],
            [639, 644],
            [650, 651],
            [654, 656],
            [659, 666],
            [668, 669],
            [672, 672],
            [674, 676],
            [680, 680],
            [684, 690],
            [694, 694],
            [696, 701],
            [704, 704],
            [706, 713],
            [715, 715],
            [718, 724],
            [726, 726],
            [729, 730],
            [732, 734],
            [736, 738],
            [740, 742],
            [744, 754],
            [756, 756],
            [758, 759],
            [761, 761],
            [763, 764],
            [766, 767],
            [771, 773],
            [775, 778],
            [780, 780],
            [782, 782],
            [784, 784],
            [786, 787],
            [791, 791],
            [793, 797],
            [800, 802],
            [805, 807],
            [809, 811],
            [814, 818],
            [821, 821],
            [823, 823],
            [825, 825],
            [827, 828],
            [830, 832],
            [834, 834],
            [836, 839],
            [842, 846],
            [848, 856],
            [858, 860],
            [863, 868],
            [871, 872],
            [874, 876],
            [878, 882],
            [884, 884],
            [886, 889],
            [891, 894],
            [896, 896],
            [898, 899],
            [901, 905],
            [907, 910],
            [912, 914],
            [916, 918],
            [920, 929],
            [931, 931],
            [933, 933],
            [936, 937],
            [939, 939],
            [943, 943],
            [945, 946],
            [948, 948],
            [950, 951],
            [955, 955],
            [959, 959],
            [961, 965],
            [967, 970],
            [972, 972],
            [975, 976],
            [978, 980],
            [983, 985],
            [987, 988],
            [990, 993],
            [995, 995],
            [997, 999],
            [1002, 1005],
            [1007, 1007],
            [1012, 1022],
            [1025, 1036],
            [1038, 1040],
            [1044, 1047],
            [1049, 1052],
            [1054, 1065],
            [1069, 1073],
            [1075, 1075],
            [1077, 1077],
            [1079, 1079],
            [1082, 1089],
            [1091, 1094],
            [1096, 1096],
            [1098, 1102],
            [1104, 1106],
            [1110, 1113],
            [1117, 1117],
            [1119, 1129],
            [1131, 1131],
            [1135, 1135],
            [1137, 1137],
            [1139, 1147],
            [1149, 1150],
            [1152, 1153],
            [1155, 1156],
            [1159, 1161],
            [1164, 1164],
            [1166, 1167],
            [1169, 1171],
            [1173, 1178],
            [1182, 1189],
            [1192, 1192],
            [1194, 1194],
            [1199, 1199],
            [1201, 1201],
            [1204, 1204],
            [1210, 1210],
            [1212, 1212],
            [1214, 1216],
            [1221, 1227],
            [1230, 1231],
            [1233, 1233],
            [1235, 1235],
            [1238, 1238],
            [1240, 1252],
            [1254, 1257],
            [1261, 1261],
            [1263, 1265],
            [1267, 1267],
            [1269, 1275],
            [1277, 1284],
            [1286, 1287],
            [1289, 1293],
            [1295, 1295],
            [1298, 1300],
            [1302, 1302],
            [1305, 1307],
            [1310, 1317],
            [1319, 1319],
            [1323, 1323],
            [1326, 1326],
            [1328, 1336],
            [1339, 1340],
            [1342, 1345],
            [1348, 1352],
            [1354, 1358],
            [1360, 1360],
            [1363, 1363],
            [1365, 1367],
            [1370, 1372],
            [1374, 1374],
            [1376, 1376],
            [1379, 1381],
            [1383, 1385],
            [1387, 1387],
            [1392, 1393],
            [1397, 1397],
            [1401, 1401],
            [1403, 1403],
            [1406, 1406],
            [1409, 1410],
            [1412, 1413],
            [1415, 1415],
            [1417, 1418],
            [1421, 1421],
            [1423, 1423],
            [1427, 1427],
            [1429, 1431],
            [1433, 1435],
            [1439, 1442],
            [1444, 1448],
            [1450, 1450],
            [1456, 1465],
            [1467, 1475],
            [1477, 1477],
            [1480, 1490],
            [1492, 1493],
            [1495, 1508],
            [1510, 1510],
            [1512, 1512],
            [1515, 1515],
            [1517, 1517],
            [1519, 1522],
            [1524, 1529],
            [1531, 1536],
            [1538, 1538],
            [1540, 1548],
            [1550, 1552],
            [1556, 1556],
            [1558, 1559],
            [1561, 1564],
            [1566, 1568],
            [1570, 1573],
            [1575, 1582],
            [1585, 1587],
            [1589, 1590],
            [1592, 1592],
            [1594, 1594],
            [1598, 1598],
            [1602, 1602],
            [1604, 1606],
            [1608, 1608],
            [1611, 1611],
            [1614, 1614],
            [1616, 1616],
            [1619, 1619],
            [1622, 1623],
            [1628, 1628],
            [1630, 1632],
            [1636, 1645],
            [1649, 1649],
            [1651, 1651],
            [1653, 1658],
            [1660, 1661],
            [1663, 1663],
            [1665, 1665],
            [1667, 1667],
            [1670, 1671],
            [1675, 1675],
            [1680, 1680],
            [1683, 1690],
            [1692, 1692],
            [1695, 1697],
            [1699, 1702],
            [1706, 1707],
            [1710, 1715],
            [1717, 1723],
            [1725, 1725],
            [1728, 1728],
            [1730, 1737],
            [1739, 1739],
            [1741, 1741],
            [1744, 1748],
            [1750, 1751],
            [1754, 1756],
            [1758, 1759],
            [1761, 1762],
            [1764, 1764],
            [1766, 1766],
            [1768, 1770],
            [1772, 1772],
            [1774, 1775],
            [1778, 1787],
            [1790, 1790],
            [1792, 1795],
            [1797, 1800],
            [1802, 1802],
            [1804, 1806],
            [1808, 1811],
            [1813, 1816],
        ],
    ),
    "fsroot/spec_win/image/scenario/chara_face": (
        "5193846d11643ac10dfe352091cf80d243fc1fe9cbdad00cec208ed02d9aa8ff",
        [[0, 2343]],
    ),
    "fsroot/spec_win/image/scenario/cutin": (
        "622f05a305934a2ed967f0fe2297253a73ce9fcce96381d00281c59c20c8378a",
        [[0, 7]],
    ),
    "fsroot/spec_win/image/scenario/event": (
        "20d9745d763ed77c209b093ac653aa1d566caeff9a1c7b440d7cfc6cd4c35070",
        [
            [13, 13],
            [17, 17],
            [19, 20],
            [22, 22],
            [24, 25],
            [27, 27],
            [35, 35],
            [38, 38],
            [43, 43],
            [46, 47],
            [52, 52],
            [69, 69],
            [76, 79],
            [83, 83],
            [85, 86],
            [97, 97],
            [100, 100],
            [104, 104],
            [106, 106],
            [125, 125],
            [130, 132],
        ],
    ),
    "fsroot/spec_win/image/scenario/staging": (
        "109df79b0fbeebcdb0087eb1a2807349569c21acbef1b2d2d772a5b5a3502d1f",
        [[0, 25]],
    ),
    "fsroot/spec_win/ssdata/cu_bac_01": (
        "131141181ee982f0a920519062023a1e15373a794e1cc362dd8a7da2b351fa47",
        [[0, 10], [12, 12], [14, 16]],
    ),
    "fsroot/spec_win/ssdata/cu_bgm_01": (
        "d8998489baa2d78f254d4d7a755069d5b7de973eec984445c2214599720de8f0",
        [[0, 42], [44, 123], [125, 157]],
    ),
    "fsroot/spec_win/ssdata/cu_eyeca": (
        "9b9b0d5b480514b355fd225e274579160e3e8555ae56b4d33311a70efb7e12f2",
        [[0, 2], [4, 39], [41, 41], [43, 56], [58, 159]],
    ),
    "fsroot/spec_win/ssdata/cu_loa_01": (
        "1109924eb3017d82bac9d86eccb3c0dd19c49db2199a29e12e046e0dfafa3fd8",
        [[0, 0], [2, 24]],
    ),
    "fsroot/spec_win/ssdata/cu_opt_01": (
        "4d59991d8a4e2ffc0ac90ed740364ad69f3eff2d569f1116cbac5df04b032733",
        [[0, 0], [2, 4], [7, 72]],
    ),
}


def check(ok):
    if not ok:
        raise GameAssetError(
            "variant", "Unexpected Cupid Parasite pair, data bounds or replacement"
        )


def require(ok):
    if not ok:
        raise FormatError("structure", "Keep line count and preserve dialogue controls")


def rz(data):
    check(len(data) >= 8 and data[:2] == b"RZ")
    n = int.from_bytes(data[2:6], "big")
    check(0 < n <= 64 * 1024**2)
    obj = zlib.decompressobj()
    try:
        raw = obj.decompress(data[6:], n + 1)
    except zlib.error:
        raise GameAssetError("variant", "Invalid RZ stream") from None
    check(obj.eof and len(raw) == n and not obj.unused_data and not obj.unconsumed_tail)
    return raw


def pack(raw):
    return b"RZ" + len(raw).to_bytes(4, "big") + zlib.compress(raw)


def project(raw):
    parts = raw.decode("utf-8-sig").splitlines(keepends=True)
    lines = [p.rstrip("\r\n") for p in parts]
    rows = []
    start = None
    speaker = ""
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("｛") and s.endswith("｝"):
            speaker = s[1:-1]
            start = None
            continue
        if not s or s.startswith("//"):
            start = None
            continue
        suffix = next(
            (t for t in ("<KW><WinClear ON>", "<KW>") if line.endswith(t)), ""
        )
        if (
            s.startswith(("<", "[", "#", "｛"))
            or ("<" in (line[: -len(suffix)] if suffix else line))
            or ">" in line[: -len(suffix) or None]
        ):
            speaker = ""
            start = None
            continue
        if start is None:
            start = i
        if suffix:
            text = "\n".join(lines[start : i + 1])[: -len(suffix)]
            if text.strip() and i - start <= 8:
                rows.append((start, i, text, speaker, suffix))
            start = None
            speaker = ""
    return parts, rows


class Dialogue:
    format_id = OWNER + ":tat"
    version = "1.0.0"
    api_version = 1

    def validate_config(self, c):
        require(isinstance(c, Mapping) and not c)

    def parse(self, raw, c):
        self.validate_config(c)
        require(
            type(raw) is bytes and len(raw) <= 2**20 and raw.startswith(b"\xef\xbb\xbf")
        )
        try:
            parts, rows = project(raw)
        except UnicodeError:
            raise FormatError("structure", "Invalid UTF-8") from None
        require(rows and len(parts) <= 80000 and len(rows) <= 10000)
        units = tuple(
            Unit(key=f"line-{x}", source=text, speaker=actor, order=i)
            for i, (x, y, text, actor, suffix) in enumerate(rows)
        )
        return Document(self.format_id, raw, units, sha256(raw).digest())

    def render(self, document, translations, c):
        require(type(document) is Document and isinstance(translations, Mapping))
        base = self.parse(document.raw, c)
        require(
            base == document
            and base.state == document.state
            and set(translations) <= {u.key for u in base.units}
        )
        parts, rows = project(base.raw)
        budget = len(base.raw)
        for u, (x, y, text, actor, suffix) in zip(base.units, rows, strict=True):
            target = translations.get(u.key, text)
            require(type(target) is str)
            if text == target:
                continue
            require(len(target) <= 8192 and target.count("\n") == y - x)
            for s in (text, target):
                require(
                    not any(
                        ch in "<>｛｝[]$#{}\\%"
                        or (ch != "\n" and unicodedata.category(ch).startswith("C"))
                        for ch in s
                    )
                )
                require(
                    all(
                        l.strip() and not l.strip().startswith("//")
                        for l in s.split("\n")
                    )
                )
            budget += len(target.encode()) - len(text.encode())
            require(budget <= 2**20)
            for j, line in enumerate(target.split("\n"), x):
                parts[j] = (
                    line
                    + (suffix if j == y else "")
                    + parts[j][len(parts[j].rstrip("\r\n")) :]
                )
        data = "".join(parts).encode("utf-8-sig")
        require(
            [(u.key, u.speaker, u.source) for u in self.parse(data, c).units]
            == [
                (u.key, u.speaker, translations.get(u.key, u.source))
                for u in base.units
            ]
        )
        return data


class Texture:
    codec_id = OWNER + ":rtex2"
    api_version = 1
    version = "1.0.0"
    can_write = True

    def validate_config(self, c):
        check(isinstance(c, Mapping) and not c)

    def decode(self, raw, c):
        self.validate_config(c)
        check(
            type(raw) is bytes and 40 <= len(raw) <= 64 * 1024**2 and raw[:4] == b"RTEX"
        )
        w, h, x, y, depth, n, tag, stride = struct.unpack_from("<4H4I", raw, 8)
        check(
            0 < w <= x <= 4096
            and 0 < h <= y <= 4096
            and depth == 32
            and tag == 2
            and stride == 4 * x
            and n + 32 == len(raw)
        )
        pixels = rz(raw[32:])
        check(len(pixels) == stride * y)
        frame = ImageFrame("canvas", encode_rgba_png(x, y, pixels), x, y)
        return ImageDocument(self.codec_id, raw, (frame,), sha256(raw).digest())

    def encode(self, doc, replacements, c):
        check(
            type(doc) is ImageDocument
            and isinstance(replacements, Mapping)
            and set(replacements) <= {"canvas"}
        )
        original = self.decode(doc.raw, c)
        check(doc == original and doc.state == original.state)
        if not replacements:
            return doc.raw
        x, y, pixels = decode_png_rgba(replacements["canvas"])
        frame = original.frames[0]
        check((x, y) == (frame.width, frame.height))
        if pixels == rz(doc.raw[32:]):
            return doc.raw
        packed = pack(pixels)
        return doc.raw[:20] + struct.pack("<I", len(packed)) + doc.raw[24:32] + packed


def distinct(a, b):
    if a is b:
        return False
    try:
        return not os.path.samestat(os.fstat(a.fileno()), os.fstat(b.fileno()))
    except OSError, ValueError, AttributeError:
        return True


def size(f):
    pos = f.tell()
    f.seek(0, 2)
    length = f.tell()
    f.seek(pos)
    return length


def copy(f, offset, n, out):
    f.seek(offset)
    while n:
        step = min(n, 1024**2)
        block = f.read(step)
        check(len(block) == step and out.write(block) == step)
        n -= step


class Pair:
    dialogue = Dialogue
    codec_id = OWNER + ":mem"
    api_version = 2
    batch_read_api_version = 1
    version = "1.0.0"
    can_write = True

    def validate_config(self, c):
        check(
            isinstance(c, Mapping)
            and set(c) == {"bank"}
            and type(c["bank"]) is str
            and c["bank"] in BANKS
        )

    def validate_context(self, c, *, context):
        self.validate_config(c)
        check(context.source_locale == "en")

    def snapshot(self, sources, c, context):
        self.validate_context(c, context=context)
        bank = c["bank"]
        signature, indices = BANKS[bank]
        meta, body = bank + ".memfs", bank + ".membody"
        check(set(sources) == {meta, body})
        a, b = sources[meta], sources[body]
        check(21 < size(a) <= 2**20 and 0 < size(b) <= 2**31)
        a.seek(0)
        data = a.read(size(a))
        masked = bytearray(data)
        off = 21
        rows = {}
        while data[off : off + 3] in (b"\xc8\x02\x20", b"\xc8\x02\x30"):
            fmt = "<II" if data[off + 2] == 32 else "<HH"
            width = struct.calcsize(fmt)
            check(off + 3 + width <= len(data) and len(rows) < 10000)
            pos, n = struct.unpack_from(fmt, data, off + 3)
            check(0 < n <= 64 * 1024**2 and pos + n <= size(b))
            struct.pack_into(fmt, masked, off + 3, 0, 0)
            rows[len(rows)] = pos, n, off + 3, fmt
            off += width + 4
        check(sha256(masked).hexdigest() == signature)
        prev = 0
        for pos, n, _, _ in sorted(rows.values()):
            check(pos == prev)
            prev += n
        check(prev == size(b))
        text = bank.endswith("/script")
        members = []
        for i in (i for lo, hi in indices for i in range(lo, hi + 1)):
            pos, n, _, _ = rows[i]
            b.seek(pos)
            if text:
                head = b.read(6)
                check(head[:2] == b"RZ")
                n = int.from_bytes(head[2:6], "big")
                check(0 < n <= 2**20)
            else:
                head = b.read(32)
                check(
                    len(head) == 32
                    and head[:4] == b"RTEX"
                    and struct.unpack_from("<I", head, 24)[0] == 2
                )
            members.append(
                ArchiveMember(f"p{i}", f"{i:05d}.tat" if text else f"{i:05d}.rtex", n)
            )
        return (
            ArchiveIndex(self.codec_id, tuple(members), sha256(data).digest()),
            rows,
            text,
            data,
            b,
        )

    def inspect(self, sources, c, *, context):
        return self.snapshot(sources, c, context)[0]

    def read_members(self, sources, index, keys, open_output, c, *, context):
        fresh, rows, text, data, b = self.snapshot(sources, c, context)
        check(
            fresh == index
            and fresh.state == index.state
            and type(keys) is tuple
            and len(keys) == len(set(keys))
        )
        for key in keys:
            member = fresh.member(key)
            pos, n, _, _ = rows[int(key[1:])]
            b.seek(pos)
            chunk = b.read(n)
            raw = rz(chunk) if text else chunk
            with open_output(key) as out:
                check(
                    all(distinct(out, f) for f in sources.values())
                    and len(raw) == member.size
                    and out.write(raw) == len(raw)
                )

    def read_member(self, sources, index, key, output, c, *, context):
        @contextmanager
        def target(_):
            yield output

        self.read_members(sources, index, (key,), target, c, context=context)

    def rebuild(self, sources, index, replacements, outputs, c, *, context):
        fresh, rows, text, data, b = self.snapshot(sources, c, context)
        check(
            fresh == index
            and fresh.state == index.state
            and set(outputs) == set(sources)
        )
        check(
            isinstance(replacements, Mapping)
            and set(replacements) <= {m.key for m in fresh.members}
        )
        meta, out = outputs[c["bank"] + ".memfs"], outputs[c["bank"] + ".membody"]
        check(distinct(meta, out) and not size(meta) and not size(out))
        check(
            all(
                distinct(o, f)
                for o in outputs.values()
                for f in [*sources.values(), *replacements.values()]
            )
        )
        table = bytearray(data)
        prev = 0
        for i, (pos, n, at, fmt) in sorted(rows.items(), key=lambda kv: kv[1][0]):
            key = f"p{i}"
            length = n
            if key in replacements:
                f = replacements[key]
                check(0 < size(f) <= 64 * 1024**2)
                f.seek(0)
                raw = f.read(size(f))
                b.seek(pos)
                original = b.read(n)
                if text:
                    codec = self.dialogue()
                    base = codec.parse(rz(original), {})
                    new = codec.parse(raw, {})
                    edits = {u.key: u.source for u in new.units}
                    check(codec.render(base, edits, {}) == raw)
                    packed = original if base.raw == raw else pack(raw)
                else:
                    check(original[:20] == raw[:20] and original[24:32] == raw[24:32])
                    Texture().decode(raw, {})
                    packed = raw
                length = len(packed)
                check(out.write(packed) == length)
            else:
                copy(b, pos, n, out)
            check(
                prev + length <= 2**31 and (fmt == "<II" or max(prev, length) <= 65535)
            )
            struct.pack_into(fmt, table, at, prev, length)
            prev += length
        check(meta.write(table) == len(table) and size(out) == prev)


class ReviewedPair(Pair):
    codec_id = OWNER + ':reviewed-mem'
    dialogue = ReviewedTat


def setup(context):
    context.register_package_codec(ReviewedPair())
    context.register_format(ReviewedTat())
    context.register_package_codec(Pair())
    context.register_format(Dialogue())
    context.register_image_codec(Texture())
