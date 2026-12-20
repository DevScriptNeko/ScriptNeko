# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from .workbook import Book, Document, read, need, sha256

BOOT = 217712
START = 157530528
PIN = "e47fc8aaf85b8cfa92f43a2195c9617d7aa36a28dae7d4f0b6d02926e18428fb"
POSITIONS = (372, 25460, 25588, 46972, 85784, 93720, 95768, 112920, 129304, 129560)


def roles(data):
    need(len(data) == BOOT and sha256(data).hexdigest() == PIN)
    need(read(data, 92)[0] == "CharacterName" and read(data, 112)[0] == "NameText")
    result = {}
    for pos in POSITIONS:
        key, at = read(data, pos)
        label, end = read(data, at)
        need(key.isascii() and len(key) == 2 and label and key not in result)
        result[key] = label
    return result


class Cast:
    format_id = "vn_hihiru_pack:cast"
    api_version = 1
    version = "1.0.0"
    validate_config = staticmethod(Book.validate_config)

    def parse(self, data, c):
        need(type(data) is bytes and len(data) > BOOT)
        mapping = roles(data[:BOOT])
        base = Book().parse(data[BOOT:], c)
        units = tuple(
            replace(u, speaker=mapping.get(u.speaker, u.speaker)) for u in base.units
        )
        return Document(self.format_id, data, units, base)

    def render(self, doc, edits, c):
        need(type(doc) is Document)
        checked = self.parse(doc.raw, c)
        need(doc == checked and checked.state == doc.state)
        return doc.raw[:BOOT] + Book().render(checked.state, edits, c)
