# SPDX-License-Identifier: GPL-3.0-only
"""Exact Arcade continuation projection over the existing native writers."""

from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import json
from struct import pack

from scriptneko.sdk import Cancellation, Document, FormatError

from .arcade_branch_routes import ROUTES
from .arcade_continuation import ArcadeContinuationSpeakers, VARIANT
from .arcade_flow import ArcadeContinuationFlow
from .arcade_named_image import ArcadeNamedImageText, locate
from .character_names import CharacterNamedRpyc
from .compiled import CompiledRpycLiterals, _frame
from .compiled_editable import targets


FORMAT = 'vn_renpy_container:arcade-branch-continuations'
BASES = {
    'adjacent': ArcadeContinuationSpeakers,
    'audio': ArcadeContinuationFlow,
    'named': CharacterNamedRpyc,
    'image': ArcadeNamedImageText,
}


def character_shape(options):
    values = [dict(options[name]) for name in ('names', 'definitions')]
    return sha256(json.dumps(values, sort_keys=True, ensure_ascii=True).encode('ascii')).hexdigest()


def source_shape(raw, base, cancellation):
    """Hash the native program, masking only display bytes already editable by the base."""
    frame = _frame(raw, VARIANT)
    story = CompiledRpycLiterals(cancellation).parse(raw, {'variant': VARIANT})
    substitutions = [(span.start, span.stop, repr(span.controls).encode('utf8'))
                     for span in story.state.spans if span.editable]
    if base == 'image':
        _, source, _, start, stop, controls = locate(raw, cancellation)
        program = (source.value[:start], controls, source.value[stop:])
        substitutions.append((source.start, source.stop, repr(program).encode('utf8')))
    checksum = sha256(b'Arcade continuation source shape v1\x00')
    checksum.update(sha256(frame.inactive).digest())
    checksum.update(sha256(frame.trailer).digest())
    cursor = 0
    for start, stop, stable in sorted(substitutions):
        if not cursor <= start < stop <= len(frame.payload):
            raise FormatError('layout', 'Arcade continuation display spans overlap')
        checksum.update(pack('<III', start - cursor, len(stable), 1))
        checksum.update(frame.payload[cursor:start])
        checksum.update(stable)
        cursor = stop
    checksum.update(pack('<III', len(frame.payload) - cursor, 0, 0))
    checksum.update(frame.payload[cursor:])
    return checksum.hexdigest()


class ArcadeBranchContinuations:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation or Cancellation()

    def select(self, config):
        if not isinstance(config, Mapping) or set(config) != {'source', 'options'}:
            raise FormatError('config', 'Select a qualified Arcade continuation source')
        identity = config['source']
        if type(identity) is not str or identity not in ROUTES:
            raise FormatError('config', 'Unknown Arcade continuation source')
        base, shape, names, links = ROUTES[identity]
        options = config['options']
        adapter = BASES[base]()
        adapter.validate_config(options)
        if base in ('adjacent', 'audio') and options['base'] != 'story':
            raise FormatError('config', 'Expected the original Arcade story projection')
        if character_shape(options) != names:
            raise FormatError('config', 'Arcade character metadata differs from the qualified source')
        return adapter, options, base, shape, links

    def validate_config(self, config):
        self.select(config)

    def project(self, raw, config):
        adapter, options, base, shape, links = self.select(config)
        if source_shape(raw, base, self.cancellation) != shape:
            raise FormatError('layout', 'Arcade continuation source differs outside writable displays')
        original = adapter.parse(raw, options)
        speakers = {unit.key: unit.speaker for unit in original.units}
        replacements = {}
        for key, anchors in links:
            actors = {speakers.get(anchor) for anchor in anchors}
            if speakers.get(key) != 'extend' or len(actors) != 1 or actors & {None, 'extend'}:
                raise FormatError('speaker', 'Arcade continuation anchor authority changed')
            replacements[key] = actors.pop()
        units = tuple(replace(unit, speaker=replacements[unit.key]) if unit.key in replacements else unit
                      for unit in original.units)
        return adapter, options, original, Document(FORMAT, raw, units, None, original.diagnostics)

    def parse(self, raw, config):
        return self.project(raw, config)[3]

    def render(self, document, translations, config):
        if type(document) is not Document or document.format_id != FORMAT or document.state is not None:
            raise FormatError('snapshot', 'Expected the original Arcade branch document')
        adapter, options, original, before = self.project(document.raw, config)
        if document != before:
            raise FormatError('snapshot', 'Original Arcade branch document changed')
        edits = targets(translations, {unit.key for unit in before.units})
        if document != before or document.state is not None:
            raise FormatError('snapshot', 'Arcade branch document changed during target capture')
        output = adapter.render(original, edits, options)
        fresh = self.parse(output, config)
        expected = tuple(replace(unit, source=edits.get(unit.key, unit.source)) for unit in before.units)
        if fresh.units != expected:
            raise FormatError('speaker', 'Native export changed Arcade branch attribution')
        return output
