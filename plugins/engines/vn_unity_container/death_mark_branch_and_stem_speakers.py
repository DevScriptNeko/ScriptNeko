# SPDX-License-Identifier: GPL-3.0-only
"""Source-confirmed Death Mark II actor links on one exact scenario carrier."""
from dataclasses import replace
from hashlib import sha256

from scriptneko.sdk import FormatError

from .death_mark_branch_and_stem_scope import ACTORS_BY_KEY_HASH, SCENARIO_SHA256
from .death_mark_explicit_speaker import DISPLAY_VARIANT, DeathMarkDisplayTitleSpeakers
from .snapshot import same


FORMAT = 'vn_unity_container:death-mark-ii-branch-and-stem-speakers'
VARIANT = 'death-mark-ii-bilingual-exact-branch-and-stem-v1'


class DeathMarkBranchAndStemSpeakers(DeathMarkDisplayTitleSpeakers):
    format_id = FORMAT
    variant = VARIANT

    def parse(self, raw, config):
        self.validate_config(config)
        original = DeathMarkDisplayTitleSpeakers().parse(raw,{'variant':DISPLAY_VARIANT})
        return self.project(original)

    def project(self, original):
        offset,length,_ = original.state.state
        if sha256(original.raw[offset+length:]).hexdigest()!=SCENARIO_SHA256:
            raise FormatError('metadata','Death Mark II speaker scope requires the verified native scenario member')
        found = 0
        units = []
        for unit in original.units:
            actor = ACTORS_BY_KEY_HASH.get(sha256(unit.key.encode()).hexdigest())
            if actor is not None:
                if unit.speaker not in (None,actor):
                    raise FormatError('metadata','Death Mark II native actor metadata disagrees')
                unit = replace(unit,speaker=actor)
                found+=1
            units.append(unit)
        if found!=len(ACTORS_BY_KEY_HASH):
            raise FormatError('metadata','A verified Death Mark II speech key is missing')
        return replace(original,format_id=FORMAT,units=tuple(units))

    def render(self, document, replacements, config):
        self.validate_config(config)
        original_format = DeathMarkDisplayTitleSpeakers()
        original = original_format.parse(document.raw,{'variant':DISPLAY_VARIANT})
        if not same(document,self.project(original)):
            raise FormatError('snapshot','Death Mark II source actor projection changed')
        return original_format.render(original,replacements,{'variant':DISPLAY_VARIANT})
