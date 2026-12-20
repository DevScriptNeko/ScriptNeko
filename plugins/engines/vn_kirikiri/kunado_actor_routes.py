# SPDX-License-Identifier: GPL-3.0-only
"""Collect literal scene, dialogue and speaker fields from supported KAG macros."""
import re

from .kunado_dictionary import MAX_BYTES
from .kunado_linked_dictionary import assignments
from scriptneko.sdk import FormatError


CALL = re.compile(r'@(?:api_message_code_out|api_message_code_out_window|api_message_sub_code_out)(?=[ \t])')
ARG = re.compile(r'[ \t]+([a-z_][a-z_0-9]*)=(?:"([^"\r\n]*)"|([^\s"\[\]]+))')
BRACKET_TAG = re.compile(r'\[((?:"[^"\r\n]*"|[^\]"\r\n])*)\]')
ACTIVE = re.compile(r'[A-Za-z0-9_-]{1,100}\Z')
SCENE = re.compile(r'[A-Za-z0-9_-]{1,32}\Z')


def displays(line):
    trimmed = line.strip(' \t')
    if trimmed.startswith('['):
        first = BRACKET_TAG.match(trimmed)
        if first is None:
            return None
        trimmed = '@'+first[1].rstrip(' \t')
    call = CALL.match(trimmed)
    if not call:
        return None
    pos = call.end()
    attrs = {}
    while pos < len(trimmed):
        field = ARG.match(trimmed,pos)
        if not field or field[1] in attrs:
            return None
        attrs[field[1]] = field[2]
        pos = field.end()
    scope,key,actor = (attrs.get(n) for n in ('sc','mes_no','name_no'))
    if scope and key and actor and SCENE.fullmatch(scope) and ACTIVE.fullmatch(key) and ACTIVE.fullmatch(actor):
        return scope,key,actor
    return None


def native_display_assignments(raw):
    matches = set(assignments(raw))
    if type(raw) is not bytes or len(raw)>MAX_BYTES:
        raise FormatError('limit','Scenario exceeds speaker scan bounds')
    encoding = 'utf-16' if raw.startswith(b'\xff\xfe') else 'utf-8-sig'
    for line in raw.decode(encoding,'strict').splitlines():
        entry = displays(line)
        if entry is not None:
            matches.add(entry)
    yield from sorted(matches)
