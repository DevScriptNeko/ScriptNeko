# SPDX-License-Identifier: GPL-3.0-only
"""Exact Fatal Twelve local speaker labels without recipe-supplied game text."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import struct

from .compiled_editable import EditableCompiledRpycLiterals
from .compiled_ui import CompiledDisplayText
from scriptneko.sdk import Cancellation, Document, FormatError

from .fatal_twelve_actor_names import DIALECT, MAX_METADATA, authored_names, distinguish, fail


MAGIC = b'SNFTCH\x01'
MAX_PROJECTED = 32 * 1024**2
FORMAT_ID = 'vn_renpy_container:fatal-twelve-authored-speakers'
PARENTS = {codec.format_id: codec for codec in (EditableCompiledRpycLiterals, CompiledDisplayText)}


def prefix(declaration):
    return MAGIC + struct.pack('<I', len(declaration)) + declaration


def split(raw):
    header = len(MAGIC) + 4
    if type(raw) is not bytes or not header < len(raw) <= MAX_PROJECTED or not raw.startswith(MAGIC):
        fail('Expected a bounded Fatal Twelve speaker projection')
    size, = struct.unpack_from('<I', raw, len(MAGIC))
    if not 1 <= size <= MAX_METADATA or header + size >= len(raw):
        fail('Expected a bounded original speaker declaration and native member')
    return raw[header:header+size], raw[header+size:]


class FatalTwelveAuthoredSpeakers:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT_ID

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()

    def parent(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'codec', 'native'}
                or type(config['codec']) is not str or config['codec'] not in PARENTS):
            fail('Expected an exact Fatal Twelve dialogue codec')
        native = config['native']
        if not isinstance(native, Mapping) or native.get('variant') != DIALECT:
            fail('Fatal Twelve speaker projection requires the exact installed RPYC dialect')
        codec = PARENTS[config['codec']](self.cancellation)
        codec.validate_config(native)
        return codec, native

    def validate_config(self, config):
        self.parent(config)

    def project(self, declaration, native, codec, config):
        labels = distinguish(authored_names(declaration, self.cancellation))
        document = codec.parse(native, config)
        units = tuple(replace(unit, speaker=labels.get(unit.speaker, unit.speaker)) for unit in document.units)
        return units, document

    def parse(self, raw, config):
        codec, native_config = self.parent(config)
        declaration, native = split(raw)
        units, document = self.project(declaration, native, codec, native_config)
        return Document(self.format_id, raw, units, sha256(raw).hexdigest(), document.diagnostics)

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != self.format_id:
            raise FormatError('snapshot', 'Expected the original Fatal Twelve projected document')
        codec, native_config = self.parent(config)
        declaration, native = split(document.raw)
        units, parent = self.project(declaration, native, codec, native_config)
        if document != Document(self.format_id, document.raw, units, sha256(document.raw).hexdigest(), parent.diagnostics):
            raise FormatError('snapshot', 'Fatal Twelve projected units differ from the original source')
        return prefix(declaration) + codec.render(parent, translations, native_config)

    def parse_with_cancellation(self, raw, config, cancellation):
        return self.with_cancellation(cancellation).parse(raw, config)

    def render_with_cancellation(self, document, translations, config, cancellation):
        return self.with_cancellation(cancellation).render(document, translations, config)

    def with_cancellation(self, cancellation):
        if callable(getattr(cancellation, 'check', None)):
            return type(self)(cancellation)
        if callable(cancellation):
            return type(self)(Cancellation(cancellation))
        raise FormatError('contract', 'Cancellation must be a checker or predicate')

    def validate_native_replacement(self, candidate, canonical, config):
        codec, native_config = self.parent(config)
        claimed, edited = split(candidate)
        original, expected = split(canonical)
        validator = getattr(codec, 'validate_native_replacement', None)
        if claimed != original:
            raise FormatError('snapshot', 'Fatal Twelve replacement changed immutable projection data')
        if not callable(validator):
            raise FormatError('native_replacement', 'Fatal Twelve native dialogue differs from canonical rendering')
        return validator(edited, expected, native_config)
