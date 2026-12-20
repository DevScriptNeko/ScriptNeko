# SPDX-License-Identifier: GPL-3.0-only

from collections.abc import Mapping
import re

from .literal_runs import BgiLiteralRuns, Run
from .scenario import fail

TAIL = {224432: b'\x81@', 87820: b'?\x81@'}
ATOM = b'\xd6\x06'
WORDS = re.compile(b"([A-Za-z][A-Za-z'.,!?]* +)([A-Za-z0-9][A-Za-z0-9 .,!?;'\\-]*?)( +[A-Za-z]+)")
PLAIN = re.compile("[A-Za-z0-9][A-Za-z0-9 .,!?;'\\-]{0,255}")

def anchored(raw, slot):
    prefix, found, suffix = raw.partition(ATOM)
    if not found or suffix!=TAIL[slot] or raw.count(ATOM)!=1:
        return None
    return WORDS.fullmatch(prefix)


class FurerabaTerminalGlyphRuns(BgiLiteralRuns):
    format_id = 'vn_bgi:scenario1-fureraba-terminal-d606-private'

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or set(config)!={'variant','envelope','terminal_slot'}:
            fail('config','Select an exact terminal glyph message slot')
        if config['terminal_slot'] not in {f'{slot:08x}' for slot in TAIL} or config['envelope']!='dsc1':
            fail('config','Terminal glyph slot differs from the verified source')
        BgiLiteralRuns.validate_config({key:config[key] for key in ('variant','envelope')})

    def parts(self,text,raw,relative,config):
        slot = int(config['terminal_slot'],16)
        if relative!=slot:
            return super().parts(text,raw,relative,config)
        wording = anchored(raw,slot)
        if not wording or text.encode('cp932')!=raw:
            return ()
        start,stop = wording.span(2)
        key = f'message-{slot:08x}-part-000'
        return ((Run(key,start,stop),wording[2].decode('ascii')),)

    def parse(self,raw,config):
        result = super().parse(raw,config)
        if not any(row.key==f'message-{config["terminal_slot"]}-part-000' for row in result.units):
            fail('structure','The expected ASCII prose and terminal opaque glyph were not found')
        return result

    def render(self,document,translations,config):
        self.validate_config(config)
        key = f'message-{config["terminal_slot"]}-part-000'
        if isinstance(translations,Mapping) and key in translations:
            value = translations[key]
            if type(value) is not str or not PLAIN.fullmatch(value) or value!=value.rstrip(' '):
                fail('text','The bounded prose accepts printable ASCII words and punctuation. The native glyph remains fixed.')
        return super().render(document,translations,config)
