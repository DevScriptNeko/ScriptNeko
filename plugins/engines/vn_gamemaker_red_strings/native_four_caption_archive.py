# SPDX-License-Identifier: GPL-3.0-only
"""Separate exact-edition four-callsite UI/story/atlas native archive."""
from pathlib import Path
from hashlib import sha256
import json
from .native_reviewed_ui_archive import NativeReviewedUiAndAtlasArchive
from .native_safety import configuration
from .caption_group_growth import Scope, Slot, guard, rebuild
from .native_story_archive import fail

ID='vn_gamemaker_red_strings:reviewed-ui-four-caption-atlas-growth'
VARIANT='red-strings-reviewed-ui151-four-caption-callsites-txtr8-growth-v1'
SCOPE_SHA256='e5fd89a89dca75a96605f83b62dd21d4d08a85277c8199a8017655f8c25f9f4b'


def reviewed_scope():
    with Path(__file__).with_name('reviewed_four_caption_scope.json').open('rb') as source:
        raw=source.read(8193)
    canonical=raw.replace(b'\r\n',b'\n')
    if len(raw)>8192 or b'\r' in canonical or sha256(canonical).hexdigest()!=SCOPE_SHA256:
        fail('scope','Four-callsite numeric scope differs from the pinned provider edition')
    data=json.loads(canonical)['scope']
    data['slots']=tuple(Slot(**s) for s in data['slots'])
    data['variable_name_offsets']=tuple(data['variable_name_offsets'])
    return Scope(**data)


SCOPE=reviewed_scope()


class NativeFourCaptionUiAndAtlasArchive(NativeReviewedUiAndAtlasArchive):
    codec_id=ID
    caption_names={s.key:f'native-captions/{s.key}.txt' for s in SCOPE.slots}

    @staticmethod
    def config(config):
        try:value=configuration(config)
        except ValueError:fail('config','Unstable four-caption native configuration')
        if value!={'variant':VARIANT}:fail('config','Select the exact reviewed four-caption variant')
        return value

    def reviewed_records(self,raw):
        return guard(raw,SCOPE)

    def reviewed_count(self):
        return SCOPE.original_count

    def rebuild_captions(self,raw,captions):
        return rebuild(raw,captions,SCOPE)
