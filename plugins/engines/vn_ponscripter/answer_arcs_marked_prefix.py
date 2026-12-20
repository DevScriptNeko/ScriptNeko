# SPDX-License-Identifier: GPL-3.0-only
"""Stock-bound English marked text reached after retained WH prefix controls."""
from collections.abc import Mapping
from hashlib import sha256
import re

from scriptneko.sdk import FormatError

from .scenario import LITERAL_HASH_CONFIG, UminekoWHScenario


ID = 'vn_ponscripter:umineko-wh-en-control-prefix'
VARIANT = 'umineko-wh-en-marked-prefix-v1'
CONFIG = dict(LITERAL_HASH_CONFIG, variant=VARIANT)
# These are the exact six token shapes found in the admitted source. Every
# one ends at an authored text marker. Playback commands and variables are
# intentionally outside this selection.
SPEED = r'(?:!sd|![swd][0-9]{1,6})'
COLOR = r'#[0-9a-fA-F]{6}'
PREFIX = re.compile(rf'langen(?:{SPEED}(?:@(?:{COLOR})?)?|@(?:!s0)?|{COLOR})\^')
PROTECTED = 'ff9f975b3861a30aa56fd0a466c3467b73cb9149301f2efddcef5591806657a6'


def protected_digest(state):
    digest = sha256(state.bom)
    previous = 0
    for _, start, end in state.spans:
        digest.update(state.text[previous:start].encode('utf-8'))
        previous = end
    digest.update(state.text[previous:].encode('utf-8'))
    return digest.hexdigest()


class AnswerArcsMarkedPrefix(UminekoWHScenario):
    format_id = ID

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError('config', 'Select the exact Umineko Answer Arcs English prefix format')

    @staticmethod
    def _native_text_start(content, beginning):
        previous = UminekoWHScenario._native_text_start(content, beginning)
        if previous is not None:
            return previous
        match = PREFIX.match(content, beginning)
        return None if match is None else match.end()

    def _parse(self, raw, config):
        result = super()._parse(raw, config)
        if protected_digest(result.state) != PROTECTED:
            raise FormatError('lineage', 'Native WH command and untranslated region bytes changed')
        return result

    def parse(self, raw, config):
        self.validate_config(config)
        return super().parse(raw, LITERAL_HASH_CONFIG)

    def render(self, document, translations, config):
        self.validate_config(config)
        return super().render(document, translations, LITERAL_HASH_CONFIG)
