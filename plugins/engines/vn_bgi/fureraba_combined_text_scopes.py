# SPDX-License-Identifier: GPL-3.0-only
"""Combine exact Fureraba story codecs, choices and source speaker labels."""

from collections.abc import Mapping
from dataclasses import dataclass, replace

from scriptneko.sdk import Document
from .archive import _canonical_equal
from .fureraba_bold_header import FurerabaBoldHeaderRuns
from .fureraba_extra_prologue import FurerabaExtraPrologueRuns
from .fureraba_extra_route import FurerabaExtraRouteRuns
from .fureraba_fixed_punctuation import FurerabaFixedPunctuationRuns, KEYS as punctuation_keys
from .fureraba_fixed_speaker_labels import FurerabaLineFeedSpeakerLabels, FurerabaNativeSpeakerLabels
from .fureraba_select_ex import FurerabaSelectEx
from .fureraba_story_choices import FurerabaStoryChoices
from .interior_d606_private import FurerabaInteriorGlyphRuns
from .literal_runs import BgiLiteralRuns, OPAQUE_VARIANT
from .scenario import MAX_PROJECTED_CHARACTERS, MAX_TRANSLATION_CHARACTERS, MAX_UNITS, fail
from .strict_line_feed import BgiStrictLineFeedRuns
from .terminal_d015_private import FurerabaTerminalPairRuns
from .terminal_d606_private import FurerabaTerminalGlyphRuns


BASES = {item.format_id:item for item in (
    BgiLiteralRuns,BgiStrictLineFeedRuns,FurerabaBoldHeaderRuns,FurerabaExtraPrologueRuns,FurerabaExtraRouteRuns,
    FurerabaInteriorGlyphRuns,FurerabaTerminalPairRuns,FurerabaTerminalGlyphRuns,
)}
EXTENSIONS = ('bounded_punctuation','scene_choices','two_option_choices','speaker_labels')
PLAIN = {'variant':OPAQUE_VARIANT,'envelope':'dsc1'}


@dataclass(frozen=True)
class ScopedBindings:
    keys: tuple


class FurerabaCombinedTextScopes:
    api_version,version = 1,'1.0.0'
    format_id = 'vn_bgi:scenario1-fureraba-combined-text-scopes'

    def __init__(self,cancellation=None):
        self.cancellation = cancellation

    def layers(self,config):
        if not isinstance(config, Mapping) or set(config)!={'base_codec','base_config','extensions'}:
            fail('config','Supply the verified base recipe and exact Fureraba scope extensions')
        base,extensions = config['base_codec'],config['extensions']
        if (type(base) is not str or base not in BASES or type(extensions) not in (tuple,list)
                or not extensions or any(type(scope) is not str or scope not in EXTENSIONS for scope in extensions)
                or tuple(extensions)!=tuple(scope for scope in EXTENSIONS if scope in extensions)):
            fail('config','Unknown or repeated Fureraba scope extension')
        primary = BASES[base]
        base_config = config['base_config']
        primary.validate_config(base_config)
        bindings = [('base',primary(self.cancellation),base_config)]
        for scope in extensions:
            if scope=='speaker_labels':
                if primary not in (BgiLiteralRuns,BgiStrictLineFeedRuns):
                    fail('config','The base recipe is not qualified for these source speaker labels')
                codec = FurerabaLineFeedSpeakerLabels if primary is BgiStrictLineFeedRuns else FurerabaNativeSpeakerLabels
                bindings.append((scope,codec(self.cancellation),base_config))
            else:
                codecs = {'bounded_punctuation':FurerabaFixedPunctuationRuns,
                          'scene_choices':FurerabaStoryChoices,'two_option_choices':FurerabaSelectEx}
                bindings.append((scope,codecs[scope](self.cancellation),PLAIN))
        return bindings

    @staticmethod
    def scope_keys(scope,projection,base_keys):
        if scope=='base':
            return tuple(unit.key for unit in projection.units)
        if scope=='bounded_punctuation':
            return punctuation_keys
        prefix = 'choice-' if scope=='scene_choices' else 'select-ex-'
        keys = tuple(unit.key for unit in projection.units if unit.key.startswith(prefix))
        if not keys or set(keys)&base_keys:
            fail('structure','The expected independently editable Fureraba fields were not found')
        return keys

    def parse(self,raw,config):
        units,owned,base_keys = {},[],set()
        for scope,codec,profile in self.layers(config):
            projection = codec.parse(raw,profile)
            if scope=='speaker_labels':
                for unit in projection.units:
                    if unit.key in base_keys and unit.speaker and not units[unit.key].speaker:
                        units[unit.key] = replace(units[unit.key],speaker=unit.speaker)
                owned.append(())
                continue
            keys = self.scope_keys(scope,projection,base_keys)
            by_key = {unit.key:unit for unit in projection.units}
            for key in keys:
                if key not in by_key or key in units:
                    fail('structure','The selected Fureraba scopes project conflicting native fields')
                units[key] = replace(by_key[key],order=len(units))
            if scope=='base':
                base_keys.update(keys)
            owned.append(keys)
        if len(units)>MAX_UNITS or sum(len(u.source)+len(u.speaker or '') for u in units.values())>MAX_PROJECTED_CHARACTERS:
            fail('limit','Fureraba combined text exceeds the document budget')
        return Document(self.format_id,raw,tuple(units.values()),ScopedBindings(tuple(owned)))

    def render(self,document,translations,config):
        if type(document) is not Document or not isinstance(translations,Mapping):
            fail('snapshot','Combined native text requires an inspected document and a mapping')
        checked = self.parse(document.raw,config)
        if not _canonical_equal(document,checked):
            fail('snapshot','Combined native text snapshot changed')
        known = {unit.key:unit for unit in checked.units}
        frozen = dict(translations)
        if frozen.keys()-known.keys() or any(type(text) is not str for text in frozen.values()):
            fail('text','Combined native text contains invalid or unknown targets')
        if sum(len(text) for text in frozen.values())>MAX_TRANSLATION_CHARACTERS:
            fail('limit','Combined native text targets exceed the document budget')
        result = checked.raw
        for (_,codec,profile),keys in zip(self.layers(config),checked.state.keys,strict=True):
            updates = {key:frozen[key] for key in keys if key in frozen}
            if updates:
                result = codec.render(codec.parse(result,profile),updates,profile)
        final = self.parse(result,config)
        expected = tuple((unit.key,frozen.get(unit.key,unit.source),unit.speaker) for unit in checked.units)
        if tuple((unit.key,unit.source,unit.speaker) for unit in final.units)!=expected:
            fail('structure','Combined native changes did not retain the selected fields and source speakers')
        return result
