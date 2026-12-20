# SPDX-License-Identifier: GPL-3.0-only
"""Retain exact speaker labels beside verified English guards with optional voice attributes."""

from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError
from .seven_days import CONDITION, SPEAKER
from .seven_days_display_choice import CONFIG, SevenDaysDisplayChoice, source_bytes


ID = 'vn_kirikiri:seven-days-en-supplemented-speaker-links'
EXTENDED = re.compile(
    r'\[ps n=([^\s\[\]"\x27&%|\\]{1,128})'
    r'(?: (?:v="[a-zA-Z0-9_.-]{0,128}"(?: time=100)?|time=300 v="[a-zA-Z0-9_.-]{1,128}"))?\]')
LINE_KEY = re.compile(r'line-([0-9]+)-(?:span|guarded)-[0-9]+')
PINNED_TAGS = {
    4689: (4687, '87771785b0dc75d2b76a664188aadae6c022f7d7204f4a14ab7ed69256efa942'),
    22424: (22420, 'eed62c0d90716a0cc369bbb75bb1f75b765cb42e54bec01e6ed286ab7ddf27aa'),
}
PINNED_LITERAL = re.compile(r'\[ps n=([^\s\[\]"\x27%|\\]+) v="[a-zA-Z0-9_.-]+"\]')
CONTINUATION_TAGS = {
    943: (935, '9bf93a45f51ff4edfbbde907066875e86138597fe35357b6e2fba3ce3fcf4251'),
    949: (935, '9bf93a45f51ff4edfbbde907066875e86138597fe35357b6e2fba3ce3fcf4251'),
    2696: (2688, 'efc8df910e727cc7af3e0ecc1ea414110f5612b520ff250fce44e48a9445488d'),
    3159: (3151, 'c90f33f41f449725a7eb4350bb8dee6e9516671d9e3c3d741609dcafe454aeb1'),
    4277: (4268, 'daf3b2df9c862bc00a5fc36888d80fd3316238bce500399d2469d4416a117f75'),
    4564: (4556, '9bf93a45f51ff4edfbbde907066875e86138597fe35357b6e2fba3ce3fcf4251'),
    4695: (4687, '87771785b0dc75d2b76a664188aadae6c022f7d7204f4a14ab7ed69256efa942'),
    5829: (5821, '9bf93a45f51ff4edfbbde907066875e86138597fe35357b6e2fba3ce3fcf4251'),
    6467: (6459, '9bf93a45f51ff4edfbbde907066875e86138597fe35357b6e2fba3ce3fcf4251'),
    6473: (6459, '9bf93a45f51ff4edfbbde907066875e86138597fe35357b6e2fba3ce3fcf4251'),
    6930: (6922, '78f86bac948f30e1b1d21d86df0e34e451a644d9bb9e29ee9a1916418ff2083f'),
    11334: (11326, 'bcc86eaecac543f266f869e56f8670631040889edb2ea1db2e9c3e4afeb9a205'),
    11489: (11481, '6c4ae3f203a684584dce18c684c213675bd65935485c3b1a53f8f18e94ff7aa9'),
    11678: (11670, '491eeba2b12fcd704116ea8be6220a38b6c0f1e9564c8854ae2f2b0ddabe1a9c'),
    14868: (14860, '8e0d5d41b11456bf8a3468e0bdf63b913c3c61214c72587ae6e6c972a43f6619'),
    18410: (18401, '33246d8f10bf88c356cf18e0cc9681d6c145984596c7be1f6d59ac20e840784b'),
    20935: (20927, 'd899492e6e98b04b9ccf47349b1ca5cfdfb58e6bc1724365f1a6798a94136e46'),
    20944: (20936, '63260648cb90736ecf1f0d100ce247103c990139df0ac6be1249051e6eee14d2'),
    20945: (20936, '3892c4abe22d0ef4254a89fd653edaca636ad6fe98e83327bbb2d5ee1860a941'),
    34031: (34023, 'bf853180d89244faa7e03f6a79f35cf2bb57836e8b4ddcc3c60d8e43fb8c92d9'),
}
DISPLAY_CONTROL = re.compile(r'\[(?:r|「|」|『|』)\]')


def additional_witnesses(rows):
    values = {}
    for line,(tag_line,pin) in PINNED_TAGS.items():
        if len(rows)<line or rows[line-2].strip()!=CONDITION:
            return {}
        tag = rows[tag_line-1].strip()
        match = PINNED_LITERAL.fullmatch(tag)
        if (match is None or match[1].startswith('&') or sha256(tag.encode()).hexdigest()!=pin
                or any(row.strip() and not row.lstrip().startswith(';') for row in rows[tag_line:line-2])):
            return {}
        values[line-1] = match[1]
    return values


def source_witness(rows,unit):
    match = LINE_KEY.fullmatch(unit.key)
    if match is None:
        return None
    line = int(match[1])-1
    if line<2 or rows[line-1].strip()!=CONDITION:
        return None
    witness = rows[line-2].strip()
    if not witness or witness.startswith(';'):
        if line<3:
            return None
        witness = rows[line-3].strip()
    native = SPEAKER.fullmatch(witness) or EXTENDED.fullmatch(witness)
    return native[1] if native else None


def display_only(text):
    plain = DISPLAY_CONTROL.sub('',text)
    return bool(text.strip()) and not text.lstrip().startswith(('@','*',';')) and '[' not in plain and ']' not in plain


def continuation_witness(rows,line):
    pinned = CONTINUATION_TAGS.get(line)
    if pinned is None or len(rows)<line or rows[line-2].strip()!=CONDITION:
        return None
    source,pin = pinned
    tag = rows[source-1].strip()
    match = SPEAKER.fullmatch(tag) or PINNED_LITERAL.fullmatch(tag)
    if match is None or match[1].startswith('&') or sha256(tag.encode()).hexdigest()!=pin:
        return None
    cursor = line-3
    count = 0
    while cursor>=source:
        tail = rows[cursor].strip()
        if not tail or tail.startswith(';'):
            cursor -= 1
            continue
        if cursor<source+4 or (tail,rows[cursor-2].strip(),rows[cursor-4].strip())!=('[endif]','[else]',CONDITION):
            return None
        english,alternate = rows[cursor-3],rows[cursor-1]
        if not (display_only(english) and display_only(alternate)
                and (english.rstrip().endswith('[r]') or alternate.rstrip().endswith('[r]'))):
            return None
        cursor -= 5
        count += 1
    return match[1] if cursor==source-1 and count else None


class SevenDaysSpeakerLinks:
    api_version = 1
    version = '1.0.0'
    format_id = ID

    def validate_config(self,config):
        SevenDaysDisplayChoice().validate_config(config)

    def parse(self,raw,config):
        original = SevenDaysDisplayChoice().parse(raw,config)
        lines = source_bytes(raw)[2:].decode('utf-16-le').splitlines()
        additional = additional_witnesses(lines)
        units = []
        for unit in original.units:
            if not unit.speaker:
                match = LINE_KEY.fullmatch(unit.key)
                fixed = additional.get(int(match[1])-1) if match else None
                inherited = continuation_witness(lines,int(match[1])) if match else None
                unit = replace(unit,speaker=fixed or source_witness(lines,unit) or inherited)
            units.append(unit)
        return replace(original,format_id=ID,units=tuple(units))

    def render(self,document,translations,config):
        if type(document) is not Document or not isinstance(translations,Mapping) or self.parse(document.raw,config)!=document:
            raise FormatError('snapshot','Use the verified Seven Days speaker links')
        baseline = SevenDaysDisplayChoice()
        raw = baseline.render(baseline.parse(document.raw,config),translations,config)
        new = self.parse(raw,config)
        if [(unit.key,unit.speaker) for unit in new.units]!=[(unit.key,unit.speaker) for unit in document.units]:
            raise FormatError('speaker_links','Seven Days translation would change source speaker metadata')
        return raw
