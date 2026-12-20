# SPDX-License-Identifier: GPL-3.0-only
"""Native Letter speech, question and choice fields with protected style tokens.

Local static format facts: VNActions say=1, question=3, choice=4;
VNManager passes question.vntext and choice.vntext to the corresponding UI.
ID0 is inactive editor data;39 and30 use localization identifiers and stay opaque.
No closed implementation or game content is incorporated.
"""
from collections.abc import Mapping
import re
from scriptneko.sdk import FormatError
from .letter_xml_dialogue import LetterXmlDialogue, plain

CONFIG = {'variant': 'letter-vnstagedata-say-question-choice-v1'}
STYLE = re.compile(r'\[/?[ib]\]')


class LetterNativeText(LetterXmlDialogue):
    format_id = 'vn_unity_container:letter-native-text'

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError('config', 'Select the native Letter speech/question/choice variant')

    def item_text(self, attrs):
        if attrs.get('id') == '1':
            return super().item_text(attrs)
        if attrs.get('id') in ('3', '4') and plain(attrs.get('vntext')):
            return attrs['vntext'], None
        return None

    def valid_target(self, unit, value):
        return plain(value) and STYLE.findall(value) == STYLE.findall(unit.source)
