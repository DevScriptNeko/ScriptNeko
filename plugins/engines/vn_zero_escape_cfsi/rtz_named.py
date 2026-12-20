# SPDX-License-Identifier: GPL-3.0-only
"""Attach only uniquely proved native source roster labels to Japanese RTZ units."""

from dataclasses import replace
from collections.abc import Mapping
import json

from scriptneko.sdk import Document

from .dialogue import fail
from .rtz_japanese import U32, ZtdRtzJapaneseLiterals, VARIANT, parse_case, split_plain, witnesses

ID = "vn_zero_escape_cfsi:rtz-japanese-named-literals"
FORMAT_CONFIG = {"variant":"ztd-rtz-japanese-named-subtitle-literal-v1"}
ROSTER_MARKER = b"SN-ZTD-JA-ROSTER\0"


def split_roster(raw):
    at = len(ROSTER_MARKER)
    if type(raw) is not bytes or not raw.startswith(ROSTER_MARKER) or len(raw) < at + 4:
        fail("variant", "Japanese RTZ requires native CFSI source roster context")
    size, = U32.unpack_from(raw,at)
    start = at + U32.size
    end = start + size
    if not 2 <= size <= 4096 or end >= len(raw):
        fail("bounds", "Japanese RTZ native roster exceeds its bound")
    try:
        names = json.loads(raw[start:end].decode("ascii"))
    except (UnicodeError,ValueError):
        fail("variant", "Japanese RTZ source roster has invalid framing")
    if (type(names) is not dict or len(names)>128
            or any(not k.isascii() or not k.isdecimal() or not 1 <= len(k) <= 3 or not int(k)
                   or type(v) is not str or not v.isascii() or not v.isalpha() or len(v)>32
                   for k,v in names.items())):
        fail("variant", "Japanese RTZ source roster has invalid actor slots")
    return raw[:end], {int(k):v for k,v in names.items()}, raw[end:]


class ZtdNamedRtz:
    api_version = 1
    format_id = ID
    version = "1.0.0"

    def __init__(self):
        self.native = ZtdRtzJapaneseLiterals()

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=FORMAT_CONFIG:
            fail("config", "Select the exact source roster-linked Japanese RTZ projection")

    def parse(self, raw, config):
        self.validate_config(config)
        _,names,native = split_roster(raw)
        plain,_,_,_,_,units,origins = parse_case(native)
        funcs,*_ = split_plain(plain)
        _,calls,_ = witnesses(funcs)
        out = []
        for unit,(key,_) in zip(units,origins,strict=True):
            actors = {abs(actor) for _,(_,actor) in calls[key]}
            label = names.get(next(iter(actors))) if len(actors)==1 else None
            out.append(replace(unit,speaker=label))
        return Document(ID,raw,tuple(out),origins)

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            fail("contract", "Expected exact named Japanese RTZ document and replacement mapping")
        original = self.parse(document.raw,config)
        if original!=document or original.state!=document.state:
            fail("snapshot", "Japanese RTZ speaker projection differs from its source")
        prefix,_,native = split_roster(original.raw)
        native_config = {"variant":VARIANT}
        parsed = self.native.parse(native,native_config)
        result = prefix + self.native.render(parsed,translations,native_config)
        after = self.parse(result,config)
        if tuple((u.key,u.speaker) for u in after.units)!=tuple((u.key,u.speaker) for u in original.units):
            fail("projection", "Japanese RTZ edit altered the original speaker identity")
        return result
