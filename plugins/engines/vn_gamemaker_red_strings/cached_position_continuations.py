# SPDX-License-Identifier: GPL-3.0-only
"""Preserve explicit cached NAME across the proved TBOX_POS geometry operation."""

from dataclasses import replace
import re
import unicodedata

from .cached_continuations import CachedNameContinuations
from .native_dialogue_choices import loader_view
from .preformat_literals import RESERVED, TOKEN

POSITION = re.compile(r'\[TBOX_POS:-?[0-9]{1,5},-?[0-9]{1,5}\]')
KNOWN_BEFORE_PAGE = {'[PIC', '[ID', '[MARKER_COLOR', '[SFX_PITCH'}


class CachedPositionNameContinuations(CachedNameContinuations):
    format_id = 'vn_gamemaker_red_strings:cached-position-name-continuations'
    variant = 'red-strings-native-cached-position-name-continuations-v1'

    def parse(self, raw, config):
        document = super().parse(raw, config)
        native, offsets = loader_view(document.state.text, False)
        commands = iter((offsets[token.end()-1]+1, token.group())
                        for token in TOKEN.finditer(native) if token.group().startswith('['))
        next_command = next(commands, None)
        name, continued, positioned = None, False, False
        units = []
        for unit, spans in zip(document.units, document.state.groups, strict=True):
            while next_command is not None and next_command[0] <= spans[0][0]:
                token = next_command[1]
                if token.startswith('[NAME:'):
                    label = token[6:-1]
                    name = label if (0 < len(label) <= 256 and all(
                        char not in RESERVED and not unicodedata.category(char).startswith('C')
                        for char in label)) else None
                    continued = positioned = False
                elif token in ('[CONTINUE]','[CLEAR]'):
                    continued = True
                elif POSITION.fullmatch(token):
                    positioned = True
                elif continued or token.partition(':')[0] not in KNOWN_BEFORE_PAGE:
                    # In particular, the reviewed position operation cannot
                    # authorize carrying NAME across a jump, callback or choice.
                    name, continued, positioned = None, False, False
                next_command = next(commands, None)
            if name and continued and positioned and unit.speaker is None and not unit.key.startswith('choice-'):
                unit = replace(unit, speaker=name)
            units.append(unit)
        return replace(document, units=tuple(units))
