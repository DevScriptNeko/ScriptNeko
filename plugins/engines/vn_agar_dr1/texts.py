# SPDX-License-Identifier: GPL-3.0-only
"""English DR1 1312478 fixed native LIN2 and PakText fields.
Widths derive from full framing and ordinal checks on the target build.
"""

from collections.abc import Mapping
from hashlib import sha256
import re
import struct
from scriptneko.sdk import Document, FormatError, Unit
from plugins.vn_agar.lin_text import Lin2FixedText, TERMINAL_VARIANT

BASE = {"variant": TERMINAL_VARIANT}
LIN = {"variant": "dr1-1312478-ordered-lin-fixed-v1"}
PACK = {"variant": "dr1-1312478-paktext-fixed-v1"}
# Slots verified against the local US nameplate art. Identifier 28 has no
# qualified panel. The operand is not an index into the English PAK.
NAMES = (
    "Makoto Naegi",
    "Kiyotaka Ishimaru",
    "Byakuya Togami",
    "Mondo Owada",
    "Leon Kuwata",
    "Hifumi Yamada",
    "Yasuhiro Hagakure",
    "Sayaka Maizono",
    "Kyoko Kirigiri",
    "Aoi Asahina",
    "Toko Fukawa",
    "Sakura Ogami",
    "Celeste",
    "Junko Enoshima",
    "Chihiro Fujisaki",
    "Monokuma",
    "Junko Enoshima",
    "Alter Ego",
    "Genocide Jill",
    "Headmaster",
    "Makoto's Mom",
    "Makoto's Dad",
    "Makoto's Sister",
    "Kiyotaka-Mondo",
    "Daiya Owada",
    "???",
    "Narrator",
    "Usami",
    "Monokuma Backup",
    "Monokuma Backup (R)",
    "Monokuma Backup (L)",
    "Monokuma Backup (M)",
)
SLOTS = {
    **{i: i for i in range(23)},
    23: 26,
    24: 23,
    25: 24,
    30: 25,
    33: 27,
    34: 28,
    35: 29,
    36: 30,
    37: 31,
}
WIDTHS = {
    op: size
    for size, ops in enumerate(
        (
            (0x1A, 0x1C, 0x3A, 0x3B, 0x3C),
            (3, 0x21, 0x27, 0x29, 0x2B),
            (0, 2, 5, 11, 12, 14, 0x25, 0x2A, 0x2E, 0x34),
            (1, 9, 10, 13, 15, 16, 0x14, 0x15, 0x19, 0x1B, 0x22, 0x26, 0x30),
            (4, 0x11, 0x33),
            (8, 0x1E, 0x20, 0x23),
            (),
            (0x1F,),
            (6,),
        )
    )
    for op in ops
}
FLAGS = {0x35: 4, 0x36: 5, 0x38: 5, 0x39: 5}
TOKEN = re.compile(r"<CLT(?: \d+)?>|[<>\n%#\[\]{}$\\@]")
# A single older instruction dialect has a regular text table. Keep its
# entire command stream opaque and derive no speaker for those 17 rows.
LEGACY = "84be3247d3fdc7a0b80dd5c42932df34a9ce34caab28a22b8b871d833af436d3"


def require(ok):
    if not ok:
        raise FormatError(
            "layout", "Unexpected DR1 native field or unverified control change"
        )


def commands(raw, limit):
    if sha256(raw[16:limit]).hexdigest() == LEGACY:
        return None
    out = []
    i = 16
    while i < limit:
        if limit - i < 4 and not any(raw[i:limit]):
            break
        require(i + 2 <= limit and raw[i] == 0x70)
        op = raw[i + 1]
        a = i + 2
        if op in FLAGS:
            i = a + FLAGS[op]
            while i < limit and raw[i] in (6, 7):
                i += 1 + FLAGS[op]
            require(i + 2 <= limit and raw[i : i + 2] == b"\x70\x3c")
        else:
            require(op in WIDTHS)
            i = a + WIDTHS[op]
        require(i <= limit)
        out.append((op, raw[a:i]))
    return out


def links(ops, count):
    if ops is None:
        require(count == 17)
        return {}
    labels = {}
    row = 0
    tail = []
    for op, args in ops:
        if op == 2:
            require(int.from_bytes(args, "big") == row)
            # Never carry a name over an earlier row or control transfer.
            # A speaker command is stronger than a voice, including an explicit
            # unknown or suppressed name. A sprite alone is not a speaker.
            names = [a[0] for k, a in tail if k == 0x21]
            sprites = [a[1] for k, a in tail if k == 0x1E]
            voices = [a[0] for k, a in tail if k == 8]
            if names:
                order = [k for k, _ in tail if k in (0x21, 0x1E)]
                if order[-1] == 0x21 and names[-1] in SLOTS:
                    labels[row] = (names[-1], "speaker")
            elif len(sprites) == 1 and sprites == voices and sprites[0] in SLOTS:
                labels[row] = (sprites[0], "sprite_voice")
            row += 1
            tail.clear()
        elif op in {3, 8, 0x1E, 0x21, 0x3B}:
            tail.append((op, args))
        else:
            tail.clear()
    require(row == count)
    return labels


def table(raw, lin):
    require(type(raw) is bytes and 8 <= len(raw) <= 1024**2)
    if lin:
        base = Lin2FixedText().parse(raw, BASE)
        start = struct.unpack_from("<I", raw, 8)[0]
        count = base.state.row_count
        actors = links(commands(raw, start), count)
    else:
        start = 0
        count = struct.unpack_from("<I", raw)[0]
        require(0 < count <= 65535 and 8 + 4 * count <= len(raw))
        actors = {}
    offsets = struct.unpack_from(f"<{count + 1}I", raw, start + 4)
    require(offsets[0] == 8 + count * 4)
    if not lin:
        require(offsets[-1] == len(raw))
    result = []
    for i, (a, b) in enumerate(zip(offsets, offsets[1:])):
        require(a < b <= len(raw) - start and a % 2 == b % 2 == 0 and b - a >= 4)
        buf = raw[start + a : start + b]
        require(buf.startswith(b"\xff\xfe") and buf.endswith(b"\0\0"))
        try:
            text = buf[2:].decode("utf-16-le").rstrip("\0")
        except UnicodeError as exc:
            raise FormatError("encoding", "Invalid DR1 UTF-16LE") from exc
        require(all(c.isprintable() or c in "\n\u3000" for c in text))
        if not text.strip():
            continue
        value = text.strip("\n")
        beg = start + a + 2 + 2 * (len(text) - len(text.lstrip("\n")))
        label = NAMES[SLOTS[actors[i][0]]] if i in actors else None
        result.append((i, beg, len(value.encode("utf-16-le")), value, label))
    return result


class Lin:
    api_version = 1
    format_id = "vn_agar_dr1:lin"
    version = "1.0.0"
    settings = LIN

    def validate_config(self, config):
        require(isinstance(config, Mapping) and dict(config) == self.settings)

    def parse(self, raw, config):
        self.validate_config(config)
        slots = table(raw, self.settings == LIN)
        units = tuple(
            Unit(f"row-{i:06d}", text, speaker=name, order=order)
            for order, (i, _, _, text, name) in enumerate(slots)
        )
        return Document(
            self.format_id,
            raw,
            units,
            (sha256(raw).digest(), tuple((pos, size) for _, pos, size, _, _ in slots)),
        )

    def render(self, document, translations, config):
        require(type(document) is Document and isinstance(translations, Mapping))
        base = self.parse(document.raw, config)
        require(
            base == document
            and base.state == document.state
            and translations.keys() <= {x.key for x in base.units}
        )
        result = bytearray(base.raw)
        desired = []
        for unit, (a, n) in zip(base.units, base.state[1], strict=True):
            target = translations.get(unit.key, unit.source)
            if target != unit.source:
                require(
                    type(target) is str
                    and target.strip()
                    and target == target.strip("\n")
                    and len(target) <= n // 2
                )
                require(all(c.isprintable() or c in "\n\u3000" for c in target))
                require(TOKEN.findall(target) == TOKEN.findall(unit.source))
                try:
                    data = target.encode("utf-16-le")
                except UnicodeError as exc:
                    raise FormatError("encoding", "Invalid DR1 target") from exc
                require(len(data) == n)
                result[a : a + n] = data
            desired.append((unit.key, target, unit.speaker))
        output = bytes(result)
        require(
            [(u.key, u.source, u.speaker) for u in self.parse(output, config).units]
            == desired
        )
        return output


class PakText(Lin):
    format_id = "vn_agar_dr1:paktext"
    settings = PACK
