# SPDX-License-Identifier: GPL-3.0-only
from io import BytesIO
from scriptneko.sdk import ArchiveMember
from plugins.vn_unity_container.extended_bundle import PlainUnityFSArchiveCodec, VARIANT
from plugins.vn_unity_container import serialized as ser
from .text import table, Text, CFG, SHAPES
from .art import read, need, _size

OUT = {"variant": VARIANT}
INNER = {"variant": ser.VARIANT, "unity_version": "2022.3.51f1"}


class Tables:
    def __init__(self, src, cancellation=None):
        self.src = src
        self.outer = PlainUnityFSArchiveCodec(cancellation)
        self.inner = ser.SerializedArchiveCodec(cancellation)
        need(_size(src) <= 16 * 1024**2)
        self.oi = self.outer.inspect(src, OUT)
        need(len(self.oi.members) == 1 and self.oi.members[0].size <= 16 * 1024**2)
        self.cab = BytesIO()
        self.outer.read_member(src, self.oi, self.oi.members[0].key, self.cab, OUT)
        self.idx = self.inner.inspect(self.cab, INNER)
        self.rows = {}
        for m in self.idx.members:
            if m.state.class_id != 114:
                continue
            io = BytesIO()
            self.inner.read_member(self.cab, self.idx, m.key, io, INNER)
            raw = io.getvalue()
            name = table(raw).name
            need(name not in self.rows)
            self.rows[name] = (m.key, raw)
        need(set(self.rows) == set(SHAPES))

    def payload(self, name):
        return self.rows[name][1]

    def members(self, file):
        for name, (key, raw) in self.rows.items():
            yield ArchiveMember(
                key,
                "tables/" + name + ".table",
                len(self.payload(name)),
                ("text", file, name),
            )

    def rebuild(self, changes):
        repl = {}
        fmt = Text()
        for m, body in changes:
            name = m.state[2]
            before = fmt.parse(self.payload(name), CFG)
            blob = read(body, 0, _size(body))
            doc = fmt.parse(blob, CFG)
            values = {u.key: u.source for u in doc.units}
            need(fmt.render(before, values, CFG) == blob)
            repl[m.key] = BytesIO(blob)
        cab = BytesIO()
        self.inner.rebuild(self.cab, self.idx, repl, cab, INNER)
        output = BytesIO()
        self.outer.rebuild(
            self.src, self.oi, {self.oi.members[0].key: cab}, output, OUT
        )
        fresh = Tables(output)
        for name, (key, raw) in self.rows.items():
            need(
                fresh.rows[name] == (key, repl[key].getvalue() if key in repl else raw)
            )
        return output.getvalue()
