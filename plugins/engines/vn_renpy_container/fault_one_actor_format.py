# SPDX-License-Identifier: GPL-3.0-only
"""Exact local input projection for the nominated fault Japanese scripts."""
from dataclasses import replace

from .compiled import CANDIDATE_RPC2_VARIANT
from .compiled_editable import EditableCompiledRpycLiterals
from .fatal_twelve_actor_format import FatalTwelveAuthoredSpeakers
from scriptneko.sdk import FormatError

from .fault_one_actor_metadata import names


FORMAT_ID = 'vn_renpy_container:fault-one-local-character-labels'


class FaultCharacterLabels(FatalTwelveAuthoredSpeakers):
    format_id = FORMAT_ID

    def parent(self, config):
        codec = EditableCompiledRpycLiterals(self.cancellation)
        codec.validate_config(config)
        if dict(config) != {'variant': CANDIDATE_RPC2_VARIANT}:
            raise FormatError('config', 'Expected the exact fault compiled dialect')
        return codec, config

    def project(self, declaration, native, codec, config):
        labels = names(declaration, self.cancellation)
        document = codec.parse(native, config)
        units = tuple(replace(unit, speaker=labels.get(unit.speaker, unit.speaker)) for unit in document.units)
        return units, document
