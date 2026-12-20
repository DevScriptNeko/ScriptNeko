# SPDX-License-Identifier: GPL-3.0-only
"""Independent Hoshizora native message operands with immutable copy boundaries.

Native flag expressions, source addresses, handler bodies and opaque trailer
remain fixed. Prefix relationships are observed data, not inferred prose.
"""

from collections.abc import Mapping
from dataclasses import dataclass, fields
from hashlib import sha256
import re

from scriptneko.sdk import Document, Unit
from . import hcb_paired as old

FORMAT = "vn_fvp_plain:hcb-native-message"
VARIANT = "hoshimemo-hd-cp932-native-operands-v1"
END = "[[~E]]"
TOKEN = re.compile(r"\[\[(?:~[12E]?|C\d{3}:[^\[\]\r\n]*|[RBE]\d{3})\]\]")
EDITION = (
    8612284,
    314657,
    315746,
    314100,
    "80efe97158abfeadb3255453b74e803f0a9395b73a3fbc8cb565140fd873fb25",
)
UI = (
    (
        317058,
        317075,
        0,
        "5c09d4fc432923cee65da7c7c52d7b65d202b47d2a7578b99ed3263afe0b5d33",
    ),
    (
        418844,
        421047,
        2,
        "750d7a6c99ee5466cf529f9b83476a351da6bc2cb48a2cdec560d8412dfba2ee",
    ),
)


def config(value):
    if not isinstance(value, Mapping) or value.get("variant") != VARIANT:
        old.fail("config", "Select the exact native Hoshizora operand variant")
    cfg = dict(value)
    cfg["variant"] = old.VARIANT
    cfg = old.config(cfg)
    if (
        cfg["original_code_end"],
        cfg["first_call"],
        cfg["second_call"],
        cfg["name_call"],
        cfg["tail_sha256"],
    ) != EDITION:
        old.fail(
            "config",
            "Hoshizora message handlers differ from their qualified source edition",
        )
    return cfg


@dataclass(frozen=True)
class Operand:
    first: int
    first_end: int
    second: int | None
    second_end: int | None
    after: int
    source: str
    speaker: str | None
    kind: str
    controls: tuple


@dataclass(frozen=True)
class State:
    code_end: int
    digest: bytes
    operands: tuple


def same(a, b):
    if type(a) is not type(b):
        return False
    if type(a) is tuple:
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    if type(a) in (State, Operand, Unit, Document):
        return all(same(getattr(a, f.name), getattr(b, f.name)) for f in fields(a))
    return type(a) in (str, int, bytes, type(None)) and a == b


def ruby_project(value):
    result = []
    controls = []
    i = 0
    group = 0
    while i < len(value):
        if value[i] == "[":
            end = value.find("]", i + 1)
            if end < 0:
                return None
            inner = value[i + 1 : end]
            if inner.count("|") != 1 or "[" in inner:
                return None
            ruby, base = inner.split("|")
            if not ruby or not base or old.UNSAFE.search(ruby + base):
                return None
            for key, text, native in (
                ("R", ruby, "["),
                ("B", base, "|"),
                ("E", "", "]"),
            ):
                token = f"[[{key}{group:03d}]]"
                result.append(token)
                controls.append((token, native, ""))
                result.append(text.replace("~", old.FIRST))
            group += 1
            i = end + 1
            continue
        if old.UNSAFE.search(value[i]):
            return None
        result.append(old.FIRST if value[i] == "~" else value[i])
        i += 1
    return ("".join(result), tuple(controls)) if group else None


def project(a, b=None):
    try:
        a = a.decode("cp932")
        b = b.decode("cp932") if b is not None else None
    except UnicodeError:
        return None
    if not a.strip() or b is not None and not b.strip():
        return None
    if b is None and ("[" in a or "]" in a):
        return ruby_project(a)
    if any(ch not in "%^|" for ch in old.UNSAFE.findall(a + (b or ""))):
        return None
    cut = len(b) if b is not None else len(a)
    if b is not None and not a.replace("~", " ").startswith(b.replace("~", " ")):
        return None
    result = []
    controls = []
    i = 0
    while i < len(a):
        if b is not None and cut < len(a) and i == cut:
            result.append(END)
        j = i
        while (
            j < len(a) and not a[j].isspace() and a[j] != "~" and (j == i or j != cut)
        ):
            j += 1
        first = a[i:j]
        second = b[i:j] if b is not None and i < cut else ""
        if j > i and any(c in "%^|" for c in first + second):
            token = f"[[C{len(controls):03d}:{first}]]"
            result.append(token)
            controls.append((token, first, second))
            i = j
            continue
        x = a[i]
        y = b[i] if b is not None and i < cut else None
        result.append(old.MARKERS.get((x, y), old.FIRST if x == "~" else x))
        i += 1
    return "".join(result), tuple(controls)


def consumer(raw, start, end, argc, target, syscall=False):
    at = start
    for _ in range(argc):
        if at >= end:
            return None
        op, stop = old.instruction(raw, at, end)
        if op not in (8, 9, 12):
            return None
        at = stop
        if op == 12 and at < end and raw[at] == 25:
            at += 1
    if at >= end:
        return None
    op, stop = old.instruction(raw, at, end)
    if op != (3 if syscall else 2):
        return None
    actual = int.from_bytes(raw[at + 1 : stop], "little")
    return stop if actual == target else None


def parse(raw, cfg):
    baseline = old.parse_lines(
        raw, cfg
    )  # complete grammar, targets and trailer validation
    initial = cfg["original_code_end"]
    end = baseline.code_end
    for start, stop, _, expected in UI:
        if sha256(raw[start:stop]).hexdigest() != expected:
            old.fail("layout", "Native UI argument-flow witness changed")
    names = old.speaker_map(raw, cfg, initial)
    targets = {old.integer(raw, end)}
    at = 4
    while at < end:
        op, stop = old.instruction(raw, at, end)
        if at < initial and op in (2, 6, 7):
            targets.add(old.integer(raw, at + 1))
        at = stop
    rows = []
    at = 4
    previous = 0
    while at < initial:
        first = old.string_instruction(raw, at, initial, end)
        if first is None:
            previous = at
            _, at = old.instruction(raw, at, initial)
            continue
        first_end, a = first
        following = consumer(raw, first_end, initial, 3, cfg["first_call"])
        kind = "message"
        second = None
        if following is not None and following < initial:
            candidate = old.string_instruction(raw, following, initial, end)
            if candidate is not None:
                second_end, b = candidate
                after = consumer(raw, second_end, initial, 3, cfg["second_call"])
                if after is not None:
                    second = (following, second_end, b, after)
        if following is None:
            following = consumer(raw, first_end, initial, 3, cfg["second_call"])
            kind = "unpaired-copy"
        if following is None:
            for target, _, argc, _ in UI:
                following = consumer(raw, first_end, initial, argc, target)
                if following is not None:
                    kind = "native-ui"
                    break
        if following is None:
            # TextPrint's string content is its final pushed argument; the
            # slot identifier precedes this literal in the native stack.
            following = consumer(raw, first_end, initial, 0, 123, True)
            kind = "native-ui"
        if following is None:
            previous = at
            at = first_end
            continue
        projected = project(a, second[2] if second else None)
        after = second[3] if second else following
        if second is not None and (
            projected is None or any(t in targets for t in range(first_end, after))
        ):
            second = None
            after = following
            projected = project(a)
        if projected is None or any(t in targets for t in range(first_end, after)):
            previous = at
            at = first_end
            continue
        actor = None
        if previous and raw[previous] == 2 and previous + 5 == at and at not in targets:
            actor = names.get(old.integer(raw, previous + 1))
        source, controls = projected
        rows.append(
            Operand(
                at,
                first_end,
                second[0] if second else None,
                second[1] if second else None,
                after,
                source,
                actor,
                kind,
                controls,
            )
        )
        if len(rows) > old.MAX_UNITS:
            old.fail(
                "limit", "Native Hoshizora operand count exceeds its bounded document"
            )
        previous = after - (
            3 if kind == "native-ui" and raw[after - 3 : after] == b"\x03{\0" else 5
        )
        at = after
    return State(end, sha256(raw).digest(), tuple(rows))


def targets(text, row):
    if (
        type(text) is not str
        or len(text) > 8192
        or TOKEN.findall(text) != TOKEN.findall(row.source)
    ):
        old.fail(
            "control",
            "Retain every native layout, opaque word and copy-boundary token in order",
        )
    free = TOKEN.sub("", text)
    if old.UNSAFE.search(free) or "~" in free:
        old.fail(
            "control",
            "Native Hoshizora replacement introduces unqualified control syntax",
        )
    first = text.replace(END, "")
    second = text.split(END, 1)[0]
    values = []
    for ordinal, value in enumerate(
        (first, second) if row.second is not None else (first,)
    ):
        for token, a, b in row.controls:
            value = value.replace(token, a if ordinal == 0 else b)
        value = (
            value.replace(old.BOTH, "~")
            .replace(old.FIRST, "~" if ordinal == 0 else " ")
            .replace(old.SECOND, " " if ordinal == 0 else "~")
        )
        try:
            encoded = value.encode("cp932")
        except UnicodeError as error:
            raise old.FormatError(
                "encoding", "Native Hoshizora text must be representable in CP932"
            ) from error
        if not 1 <= len(encoded) <= 254:
            old.fail(
                "limit", "Native Hoshizora text must fit its one-byte string length"
            )
        values.append(encoded)
    return tuple(values)


class HcbNativeMessages:
    api_version = 1
    format_id = FORMAT
    version = "1.0.0"

    @staticmethod
    def validate_config(value):
        config(value)

    def parse(self, raw, value):
        state = parse(raw, config(value))
        units = tuple(
            Unit(f"native-{r.first:08x}", r.source, speaker=r.speaker, order=i)
            for i, r in enumerate(state.operands)
        )
        return Document(FORMAT, raw, units, state)

    def render(self, document, replacements, value):
        if type(document) is not Document or not isinstance(replacements, Mapping):
            old.fail(
                "snapshot", "Expected the native Hoshizora document and target mapping"
            )
        baseline = self.parse(document.raw, value)
        if not same(document, baseline):
            old.fail(
                "snapshot",
                "Native Hoshizora document differs from its canonical source",
            )
        if any(type(k) is not str for k in replacements) or replacements.keys() - {
            u.key for u in baseline.units
        }:
            old.fail("mapping", "Native Hoshizora target references an unknown operand")
        body = bytearray(document.raw[: baseline.state.code_end])
        changed = False
        for row, unit in zip(baseline.state.operands, baseline.units, strict=True):
            text = replacements.get(unit.key, unit.source)
            if type(text) is not str:
                old.fail(
                    "mapping",
                    "Native Hoshizora targets must be ordinary Unicode strings",
                )
            if text == unit.source:
                continue
            values = targets(text, row)
            windows = (
                ((row.first, row.first_end),)
                if row.second is None
                else ((row.first, row.first_end), (row.second, row.second_end))
            )
            for (start, stop), data in zip(windows, values, strict=True):
                changed = True
                push = bytes((14, len(data) + 1)) + data + b"\0"
                if stop - start < 5:
                    if len(push) != stop - start:
                        old.fail(
                            "limit",
                            "Short native string windows require an exact encoded byte length",
                        )
                    body[start:stop] = push
                    continue
                if len(body) + len(push) + 5 > old.LIMIT:
                    old.fail(
                        "limit", "Native Hoshizora output exceeds its bounded code size"
                    )
                body[start:stop] = (
                    b"\6" + old.U32.pack(len(body)) + bytes(stop - start - 5)
                )
                body.extend(push + b"\6" + old.U32.pack(stop))
        if not changed:
            return document.raw
        old.U32.pack_into(body, 0, len(body))
        output = bytes(body) + document.raw[baseline.state.code_end :]
        fresh = self.parse(output, value)
        expected = [
            (u.key, replacements.get(u.key, u.source), u.speaker)
            for u in baseline.units
        ]
        if [(u.key, u.source, u.speaker) for u in fresh.units] != expected:
            old.fail(
                "integrity",
                "Native Hoshizora export changed operand identities, protected controls or source actors",
            )
        return output
