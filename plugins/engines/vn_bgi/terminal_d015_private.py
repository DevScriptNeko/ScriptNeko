# SPDX-License-Identifier: GPL-3.0-only

from collections.abc import Mapping

from .literal_runs import BgiLiteralRuns, Run
from .scenario import fail
from .terminal_d606_private import PLAIN, WORDS

PAIR = b'\xd0\x15'
MARKER = PAIR*2
SLOTS = {'a_prologue01': {122304: b'\x81@'}, 'a_prologue03': {103496: b'\x81@', 160100: b'\x81@'}, 'b_days_0426': {26404: b'!\x81@'}, 'b_himari_insert03': {12816: b'!!\x81@', 62536: b'\x81@', 122224: b'!\x81@'}}

def key(slot):
    return f'message-{slot:08x}-part-000'


def span(raw, tail):
    head, found, suffix = raw.partition(MARKER)
    if not found or suffix != tail or raw.count(PAIR) != 2:
        return None
    phrase = WORDS.fullmatch(head)
    return phrase.span(2) if phrase else None


class FurerabaTerminalPairRuns(BgiLiteralRuns):
    format_id = 'vn_bgi:scenario1-fureraba-terminal-d015-private'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or set(config) != {'variant','envelope','member'}:
            fail('config','Select an exact Fureraba terminal pair scope')
        if type(config['member']) is not str or config['member'] not in SLOTS or config['envelope'] != 'dsc1':
            fail('config','Select a verified Fureraba scenario member')
        BgiLiteralRuns.validate_config({name:config[name] for name in ('variant','envelope')})

    def parts(self, text, raw, relative, config):
        tail = SLOTS[config['member']].get(relative)
        if tail is None:
            return super().parts(text,raw,relative,config)
        bounds = span(raw,tail)
        if bounds is None or text.encode('cp932') != raw:
            return ()
        start, stop = bounds
        return ((Run(key(relative),start,stop),raw[start:stop].decode('ascii')),)

    def parse(self, raw, config):
        parsed = super().parse(raw,config)
        if not {key(slot) for slot in SLOTS[config['member']]} <= {row.key for row in parsed.units}:
            fail('structure','The expected fixed terminal pairs and surrounding ASCII prose were not found')
        return parsed

    def render(self, document, translations, config):
        self.validate_config(config)
        if isinstance(translations, Mapping):
            for slot in SLOTS[config['member']]:
                if key(slot) not in translations:
                    continue
                value = translations[key(slot)]
                if type(value) is not str or not PLAIN.fullmatch(value) or value != value.rstrip(' '):
                    fail('text','Use plain ASCII prose. The surrounding native pairs and punctuation remain fixed.')
        return super().render(document,translations,config)
