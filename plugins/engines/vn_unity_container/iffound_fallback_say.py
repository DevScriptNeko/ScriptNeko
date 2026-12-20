# SPDX-License-Identifier: GPL-3.0-only
"""Staged format for a native Fungus Say.storyText whose localization index is -1."""
from collections.abc import Mapping
from dataclasses import dataclass
from struct import pack

from scriptneko.sdk import Document, FormatError, Unit
from .iffound_actor_facts import Fields, say
from .iffound_controlled import allowed, controls, projection, split

FORMAT = 'vn_unity_container:iffound-fungus-fallback'
CONFIG = {'variant':'unity-2019-3-iffound-fungus-fallback-v1'}
KEY = 'story-text'
MAX_OBJECT = 1024**2


@dataclass(frozen=True)
class Line:
    raw: bytes
    actor: tuple
    text: str
    field: tuple


def read_native(raw):
    if type(raw) is not bytes or not 28 <= len(raw) <= MAX_OBJECT:
        raise ValueError('Invalid native Say object extent')
    actor = say(raw)
    if actor[1] == 0:
        raise ValueError('Expected a source-derived non-null Fungus Character pointer')
    fields = Fields(raw)
    fields.text()
    fields.number('i')
    fields.text()
    fields.number('i')
    start = fields.pos
    text = fields.text()
    if not allowed(text):
        raise ValueError('Unsupported native fallback story text')
    return Line(raw,actor,text,(start,fields.pos))


class IfFoundFallbackSay:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(value):
        if not isinstance(value,Mapping) or dict(value) != CONFIG:
            raise FormatError('config','Select the exact If Found Fungus fallback variant')

    def parse(self, raw, config):
        self.validate_config(config)
        payload, labels = split(raw)
        if labels.keys() != {0}:
            raise FormatError('layout','Expected a single source-derived Fungus actor')
        try:
            native = read_native(payload)
        except ValueError as error:
            raise FormatError('layout','Malformed or unsupported original Fungus dialogue') from error
        return Document(FORMAT,raw,(Unit(KEY,native.text,speaker=labels[0],order=0),),native)

    def render(self, doc, replacements, config):
        if type(doc) is not Document or not isinstance(replacements,Mapping):
            raise FormatError('snapshot','Expected a parsed Fungus fallback snapshot')
        baseline = self.parse(doc.raw,config)
        if baseline != doc or baseline.state != doc.state:
            raise FormatError('snapshot','Fungus fallback snapshot changed')
        edits = dict(replacements)
        if edits.keys() - {KEY}:
            raise FormatError('literal','Unknown Fungus story text')
        original, = baseline.units
        value = edits.get(KEY,original.source)
        if value == original.source:
            return doc.raw
        if not allowed(value) or controls(value) != controls(original.source):
            raise FormatError('literal','Preserve the original Fungus controls and markup')
        encoded = value.encode('utf-8')
        if len(encoded) > 65536:
            raise FormatError('limit','Fungus story text exceeds 64 KiB')
        native = baseline.state
        start, stop = native.field
        payload = native.raw[:start] + pack('<I',len(encoded)) + encoded + bytes(-len(encoded)%4) + native.raw[stop:]
        result = projection(payload,{0:original.speaker})
        fresh = self.parse(result,config)
        verified, = fresh.units
        if fresh.state.actor != native.actor or (verified.key,verified.source,verified.speaker) != (
                KEY,value,original.speaker):
            raise FormatError('verify','Edited Fungus dialogue failed native actor and text verification')
        return result
