# SPDX-License-Identifier: GPL-3.0-only
"""Independent NeXAS literal text with immutable native control packets.

Uses the existing closed Steam table/operand grammar. No foreign executable,
game code, or upstream implementation is incorporated.
"""

from collections.abc import Mapping
from dataclasses import dataclass, fields
from hashlib import sha256
import re

from scriptneko.sdk import Document, Unit
from . import scenario as old

FORMAT = "vn_majikoi:messages"
VARIANT = "majikoi-pac3-cp932-v1"
TOKEN = re.compile(r"\[\[NX(?:C\d{4}:[^\[\]\r\n]*|S\d{4}:1B20|[BRE]\d{4})\]\]")
CONTROL = re.compile(r'@(?:v(?:MOB|[BCDEFGHIJKLMTYUZ])?[0-9]{8}|[sw][0-9]{4}|i[0-9]{2}|[nkheHa])')


def project(text, *, voice_suffix_ids):
    if '[[NX' in text or any(ord(c)<32 or ord(c)==127 for c in text):
        return None
    controls=[]
    out=[]
    cursor=0
    while True:
        at=text.find('@',cursor)
        if at<0:
            out.append(text[cursor:])
            break
        match=CONTROL.match(text,at)
        if not match or len(controls)>=2048:
            return None
        native=match[0]
        if native.startswith('@v') and text[at+2:at+11] in voice_suffix_ids:
            native=text[at:at+11]
        token=f'[[NXC{len(controls):04d}:{native}]]'
        controls.append((token,native))
        out.extend((text[cursor:at],token))
        cursor=at+len(native)
    return ''.join(out),tuple(controls)


@dataclass(frozen=True)
class Field:
    start: int
    end: int
    controls: tuple


@dataclass(frozen=True)
class State:
    digest: bytes
    fields: tuple


def same(a, b):
    if type(a) is not type(b):
        return False
    if type(a) is tuple:
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    if type(a) in (Document, Unit, State, Field):
        return all(same(getattr(a, f.name), getattr(b, f.name)) for f in fields(a))
    return type(a) in (str, int, bytes, type(None)) and a == b


def decode_target(text, source, controls):
    if (
        type(text) is not str
        or len(text) > 65536
        or TOKEN.findall(text) != TOKEN.findall(source)
    ):
        old.fail(
            "controls",
            "Keep the original voice and control tokens in order",
        )
    plain = TOKEN.sub("", text)
    if (
        "@" in plain
        or "[[NX" in plain
        or any(ord(c) < 32 or ord(c) == 127 for c in plain)
    ):
        old.fail(
            "controls", "NeXAS target introduces an unqualified native control packet"
        )
    native = text
    for token, value in controls:
        native = native.replace(token, value)
    try:
        encoded = native.encode("cp932")
    except UnicodeError as error:
        raise old.FormatError(
            "encoding", "NeXAS target is not representable in CP932"
        ) from error
    if not 1 <= len(encoded) <= 4090 or encoded.decode("cp932") != native:
        old.fail("encoding", "NeXAS target exceeds its native CP932 field limit")
    return encoded


class MajikoiDialogue:
    api_version = 1
    format_id = FORMAT
    version = "1.0.0"

    @staticmethod
    def _voice_ids(config):
        if not isinstance(config, Mapping):
            old.fail("config", "Select the exact protected-control NeXAS Steam variant")
        captured = dict(config)
        if (
            set(captured) not in ({"variant"}, {"variant", "voice_suffix_ids"})
            or captured.get("variant") != VARIANT
        ):
            old.fail("config", "Select the exact protected-control NeXAS Steam variant")
        values = captured.get("voice_suffix_ids", ())
        if type(values) not in (tuple, list) or len(values) > 1024:
            old.fail(
                "config",
                "NeXAS voice suffix witnesses must be bounded unique sorted native IDs",
            )
        ids = tuple(values)
        if (
            len(ids) > 1024
            or any(
                type(v) is not str or re.fullmatch(r"[0-9]{8}[abc]", v) is None
                for v in ids
            )
            or tuple(ids) != tuple(sorted(set(ids)))
        ):
            old.fail(
                "config",
                "NeXAS voice suffix witnesses must be bounded unique sorted native IDs",
            )
        return tuple(ids)

    @staticmethod
    def validate_config(config):
        MajikoiDialogue._voice_ids(config)

    def parse(self, raw, config):
        voice_ids = frozenset(self._voice_ids(config))
        spans, selected = old.strings_and_calls(raw)
        units = []
        positions = []
        budget = 0
        for index, actor in selected:
            value = old.decode_field(raw, spans[index])
            if value is None:
                continue
            projected = project(value, voice_suffix_ids=voice_ids)
            if projected is None:
                continue
            source, controls = projected
            speaker = old.decode_field(raw, spans[actor]) if actor is not None else None
            if speaker and (len(speaker) > 160 or any(ord(c) < 32 for c in speaker)):
                continue
            budget += len(source)
            if budget > 32 * 1024**2:
                old.fail(
                    "limit",
                    "NeXAS projected source exceeds its aggregate character budget",
                )
            units.append(
                Unit(
                    f"string-{index}", source, speaker=speaker or None, order=len(units)
                )
            )
            positions.append(Field(*spans[index], controls))
        return Document(
            self.format_id,
            raw,
            tuple(units),
            State(sha256(raw).digest(), tuple(positions)),
        )

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            old.fail(
                "contract",
                "Expected the original NeXAS native document and target mapping",
            )
        baseline = self.parse(document.raw, config)
        if not same(document, baseline):
            old.fail(
                "conflict",
                "NeXAS document differs from its immutable native projection",
            )
        keys = {u.key for u in baseline.units}
        if (
            len(translations) > len(keys)
            or any(type(k) is not str for k in translations)
            or translations.keys() - keys
        ):
            old.fail("key", "NeXAS target refers to an absent native string ID")
        changes = []
        size = len(document.raw)
        expected = []
        for unit, field in zip(baseline.units, baseline.state.fields, strict=True):
            target = translations.get(unit.key, unit.source)
            if type(target) is not str:
                old.fail("encoding", "NeXAS targets must be ordinary Unicode strings")
            expected.append((unit.key, target, unit.speaker))
            if target == unit.source:
                continue
            encoded = decode_target(target, unit.source, field.controls)
            size += len(encoded) - (field.end - field.start)
            if size > old.MAX_BYTES:
                old.fail("limit", "NeXAS rebuilt native script exceeds its byte budget")
            changes.append((field.start, field.end, encoded))
        if not changes:
            return document.raw
        body = bytearray()
        position = 0
        for start, end, value in sorted(changes):
            body.extend(document.raw[position:start])
            body.extend(value)
            position = end
        body.extend(document.raw[position:])
        output = bytes(body)
        fresh = self.parse(output, config)
        if [(u.key, u.source, u.speaker) for u in fresh.units] != expected:
            old.fail(
                "integrity",
                "NeXAS native export changed source IDs, controls, copy grammar or actors",
            )
        return output

def setup(context):
    from .face import FaceArchive
    context.register_format(MajikoiDialogue())
    context.register_archive_codec(FaceArchive())
