# SPDX-License-Identifier: GPL-3.0-only
"""Add scene-local source speakers on the existing exact Death Mark II carrier."""

from dataclasses import replace
from hashlib import sha256

from scriptneko.sdk import FormatError

from .death_mark_branch_and_stem_speakers import DeathMarkBranchAndStemSpeakers
from .death_mark_resume_and_title_scope import ACTORS_BY_KEY_HASH


FORMAT = 'vn_unity_container:death-mark-ii-resume-and-local-title-speakers'
VARIANT = 'death-mark-ii-bilingual-exact-resume-and-local-titles-v1'


class DeathMarkResumeAndTitleSpeakers(DeathMarkBranchAndStemSpeakers):
    format_id = FORMAT
    variant = VARIANT

    def project(self, original):
        inherited = super().project(original)
        units = []
        found = set()
        for unit in inherited.units:
            key = sha256(unit.key.encode()).hexdigest()
            actor = ACTORS_BY_KEY_HASH.get(key)
            if actor is not None:
                if key in found or unit.speaker not in (None, actor):
                    raise FormatError('metadata', 'Death Mark II resume speaker conflicts with source metadata')
                unit = replace(unit, speaker=actor)
                found.add(key)
            units.append(unit)
        if found != ACTORS_BY_KEY_HASH.keys():
            raise FormatError('metadata', 'A verified Death Mark II resume speech key is missing')
        return replace(inherited, format_id=FORMAT, units=tuple(units))


class DeathMarkHazukiSelfIdentification(DeathMarkResumeAndTitleSpeakers):
    """Use the authored DLC name after her explicit self-introduction."""

    format_id = 'vn_unity_container:death-mark-ii-hazuki-self-identification'
    variant = 'death-mark-ii-bilingual-hazuki-self-identification-v1'

    def project(self, original):
        inherited = super().project(original)
        matches = [unit for unit in inherited.units if sha256(unit.key.encode()).hexdigest() ==
                   '5e4e13a2aca76a87e90e567d070cac7791e2e2ed37a08b5cc4c6502ab9c39580']
        if len(matches) != 1 or matches[0].speaker is not None:
            raise FormatError('metadata', 'The verified Death Mark II Hazuki dialogue does not match')
        target = matches[0]
        units = tuple(replace(unit, speaker='葉月') if unit is target else unit for unit in inherited.units)
        return replace(inherited, format_id=self.format_id, units=units)


class DeathMarkLastThreeStockRoles(DeathMarkHazukiSelfIdentification):
    """Keep the rendered source title through the three verified continuations."""

    format_id = 'vn_unity_container:death-mark-ii-last-three-stock-roles'
    variant = 'death-mark-ii-bilingual-three-stock-roles-v1'
    actors = {'ed0a39fbf8a6acc4db6dcf12f4243d757201da0f736300c5c36a9257bbd48e85': 'コックリ', '13908999160ee066e63eb2462f613b655375447a3d8730dc3c83b91f51e5ccad': 'コックリ', 'ea59c98dfce3f7a49d8fecb0a1276f9574c6fdb87a9f4e7a69975c7f20781201': 'シビト'}

    def project(self, original):
        inherited = super().project(original)
        seen = set()
        units = []
        for unit in inherited.units:
            fingerprint = sha256(unit.key.encode()).hexdigest()
            actor = self.actors.get(fingerprint)
            if actor is not None:
                if fingerprint in seen or unit.speaker is not None:
                    raise FormatError('metadata', 'Death Mark II continuation conflicts with the original actor projection')
                seen.add(fingerprint)
                unit = replace(unit, speaker=actor)
            units.append(unit)
        if seen != self.actors.keys():
            raise FormatError('metadata', 'A verified Death Mark II continuation is missing')
        return replace(inherited, format_id=self.format_id, units=tuple(units))
