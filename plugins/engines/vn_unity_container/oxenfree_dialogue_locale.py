"""Explicit existing native-language view of OXENFREE DialogPackage.
SPDX-License-Identifier: GPL-3.0-only
"""
from scriptneko.sdk import FormatError
from .freeze import configuration
from .oxenfree_dialogue import OxenfreeDialogue, parse
from .oxenfree_localization import LANGUAGES


class OxenfreeDialogueLocale(OxenfreeDialogue):
    format_id = 'vn_unity_container:oxenfree-dialogue-locale'
    variant = 'oxenfree-unity6-dialogpackage-locale-v1'

    @classmethod
    def language(cls, config):
        try:
            value = configuration(config)
            if set(value) == {'variant', 'source_locale'} and value['variant'] == cls.variant:
                return LANGUAGES[value['source_locale']]
        except (KeyError, TypeError, ValueError) as error:
            raise FormatError('config', 'Invalid OXENFREE dialogue locale configuration') from error
        raise FormatError('config', 'Choose an installed OXENFREE dialogue locale')

    @classmethod
    def validate_config(cls, config):
        cls.language(config)

    def parse(self, raw, config):
        return parse(raw, self.language(config), self.format_id)
