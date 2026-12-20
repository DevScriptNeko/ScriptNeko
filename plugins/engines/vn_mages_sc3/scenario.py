# SPDX-License-Identifier: GPL-3.0-only
"""Independent explicit-map SC3 text adapter; never executes native commands.

Format/character assignment facts: CommitteeOfZero/sc3tools, commit
2945fe1a65e9e69c9c39eabcf729fd3895c4998f (MIT reference). No upstream
implementation, engine binaries, font artwork or game scripts are bundled.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit
from . import core

VARIANT = 'sc3-explicit-charset-append-v1'
SPEAKER_VARIANT = 'sc3-explicit-charset-speakers-v1'
PLACEHOLDER = re.compile('\u27e6SC3:([0-9A-F]{4})\u27e7')
MAX_UNITS = 100000
MAX_TEXT = 1000000


def fail(code, location=''):
    raise FormatError(code, 'SC3 explicit-map validation failed: ' + code, location)


def _configuration(config):
    if not isinstance(config, Mapping):
        fail('config')
    copied = {}
    for n,key in enumerate(config):
        if n >= 4 or type(key) is not str or key not in {'variant','charset','duplicate_policy','pua_policy'} or key in copied:
            fail('config')
        value = config[key]
        if type(value) is not str or len(value) > 32512:
            fail('config')
        copied[key] = value
    if (set(copied) != {'variant','charset','duplicate_policy','pua_policy'} or copied['variant'] not in (VARIANT, SPEAKER_VARIANT)
            or copied['duplicate_policy'] != 'last-code-v1' or copied['pua_policy'] != 'opaque-native-code-v1'):
        fail('config')
    charset = copied['charset']
    try:
        length = len(charset.encode('utf-8', 'strict'))
    except UnicodeError:
        fail('charset_unicode')
    if not 1 <= len(charset) <= 32512 or length > 64000:
        fail('charset_budget')
    if any(ord(c) < 32 or 127 <= ord(c) < 160 or c in '\u27e6\u27e7' for c in charset):
        fail('charset_scalar')
    return tuple((key,copied[key]) for key in sorted(copied))


@dataclass(frozen=True)
class _Snapshot:
    digest: str
    configuration: tuple


def _decode(raw, charset):
    text, opaque = [], []
    for i in range(0,len(raw),2):
        code = int.from_bytes(raw[i:i+2], 'big')
        ordinal = code - 0x8000
        if not 0 <= ordinal < len(charset):
            fail('unknown_character_code', str(code))
        character = charset[ordinal]
        if 0xe000 <= ord(character) <= 0xf8ff:
            opaque.append(code)
            text.append('\u27e6SC3:' + format(code,'04X') + '\u27e7')
        else:
            text.append(character)
    result = ''.join(text)
    if len(result) > MAX_TEXT:
        fail('unit_limit')
    return result, tuple(opaque)


def _encode(target, charset, expected_opaque, location):
    # A declared duplicate policy makes encoding deterministic. Equal source
    # targets bypass encoding entirely and retain the original native codes.
    inverse = {character:0x8000+i for i,character in enumerate(charset)
        if not 0xe000 <= ord(character) <= 0xf8ff}
    result, opaque, position = bytearray(), [], 0
    while position < len(target):
        character = target[position]
        if character == '\u27e6':
            match = PLACEHOLDER.match(target, position)
            if match is None:
                fail('opaque_placeholder', location)
            code = int(match.group(1),16)
            opaque.append(code); result.extend(code.to_bytes(2,'big')); position=match.end()
            continue
        if character == '\u27e7' or 0xe000 <= ord(character) <= 0xf8ff or character not in inverse:
            fail('unrepresentable_character', location)
        result.extend(inverse[character].to_bytes(2,'big')); position += 1
        if len(result) > core.MAX_REGION:
            fail('encoded_unit_limit', location)
    if tuple(opaque) != expected_opaque:
        fail('opaque_code_sequence_changed', location)
    return bytes(result)


def _layout(raw, configuration, check):
    try:
        script = core.scan(raw, check=check)
    except core.SC3Error as error:
        fail(error.code, 'slot-' + str(error.slot) + '-at-' + str(error.at))
    settings = dict(configuration)
    charset = settings['charset']
    units, spans = [], {}
    pairs = sorted(zip(script.index.strings,script.regions), key=lambda row:row[0].owner)
    for physical,region in pairs:
        speaker, speaker_position = None, None
        tokens = region.tokens
        if settings['variant'] == SPEAKER_VARIANT and len(tokens) >= 3 and (
            tokens[0].opcode == 1 and tokens[1].kind == 'text' and tokens[2].opcode == 2
        ):
            speaker_position = 1
            name, opaque = _decode(raw[tokens[1].start:tokens[1].end], charset)
            name = name.strip()
            if not opaque and speaker_name(name):
                speaker = name
        ordinal = 0
        for token_index, token in enumerate(tokens):
            check()
            if token.kind != 'text':
                ordinal += 1
                continue
            key = 'sc3:' + str(physical.owner) + ':' + str(ordinal)
            if token_index == speaker_position:
                continue
            text,opaque = _decode(raw[token.start:token.end],charset)
            if len(units) >= MAX_UNITS:
                fail('unit_count_limit')
            units.append(Unit(key,text,speaker=speaker if token_index > 2 else None,order=len(units)))
            spans[key] = (physical.owner,token.start,token.end,opaque)
    return script,tuple(units),spans


def speaker_name(value):
    return (type(value) is str and 0 < len(value) <= 200
            and not any(unicodedata.category(char)[0] == 'C' or char in '\u2028\u2029' for char in value))


def _identity(document):
    if (type(document) is not Document or type(document.raw) is not bytes or len(document.raw) > core.MAX_BYTES
            or type(document.format_id) is not str or type(document.api_version) is not int or document.api_version != 1
            or type(document.units) is not tuple or len(document.units) > MAX_UNITS
            or type(document.diagnostics) is not tuple or document.diagnostics or type(document.state) is not _Snapshot):
        fail('snapshot')
    rows=[]
    for unit in document.units:
        if (type(unit) is not Unit or type(unit.key) is not str or len(unit.key)>128
                or type(unit.source) is not str or len(unit.source)>MAX_TEXT
                or unit.target is not None or (unit.speaker is not None and not speaker_name(unit.speaker)) or unit.gender!='unknown'
                or type(unit.order) is not int):
            fail('snapshot')
        rows.append((unit.key,unit.source,unit.target,unit.speaker,unit.gender,unit.order))
    state = document.state
    if type(state.digest) is not str or len(state.digest)!=64 or type(state.configuration) is not tuple:
        fail('snapshot')
    # Config tuples and all their values are builtin immutable objects. Their
    # canonical shape is checked by rebuilding the configuration below.
    if len(state.configuration)!=4 or any(type(r) is not tuple or len(r)!=2 or
            any(type(v) is not str or len(v)>32512 for v in r) for r in state.configuration):
        fail('snapshot')
    return (document.raw,document.format_id,document.api_version,tuple(rows),state.digest,state.configuration)


def _targets(translations, known):
    if not isinstance(translations,Mapping):
        fail('targets_mapping')
    copied,total={},0
    for n,key in enumerate(translations):
        if n>=MAX_UNITS or type(key) is not str or key not in known or key in copied:
            fail('unknown_key')
        value=translations[key]
        if type(value) is not str or len(value)>MAX_TEXT:
            fail('target_limit',key)
        total += len(value)
        if total>core.MAX_BYTES:
            fail('aggregate_target_limit')
        copied[key]=value
    return copied


class Sc3Adapter:
    api_version = 1
    format_id = 'vn_mages_sc3:sc3'
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def _check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    def validate_config(self,config):
        _configuration(config)

    def parse(self, raw, config):
        configuration = _configuration(config)
        self._check()
        _,units,_ = _layout(raw,configuration,self._check)
        return Document(self.format_id,raw,units,_Snapshot(sha256(raw).hexdigest(),configuration))

    def render(self, document, translations, config):
        captured = _identity(document)
        configuration = _configuration(config)
        raw,format_id,_,rows,digest,saved_configuration = captured
        if format_id != self.format_id or sha256(raw).hexdigest()!=digest or saved_configuration!=configuration:
            fail('snapshot_configuration')
        script,units,spans = _layout(raw,configuration,self._check)
        canonical = tuple((u.key,u.source,u.target,u.speaker,u.gender,u.order) for u in units)
        if rows!=canonical:
            fail('snapshot_units')
        known={u.key:u.source for u in units}
        targets=_targets(translations,known)
        if _identity(document)!=captured:
            fail('snapshot_mutated_by_callback')
        charset=dict(configuration)['charset']
        changed={}
        for key,value in targets.items():
            self._check()
            if value==known[key]:
                continue
            owner,start,end,opaque=spans[key]
            encoded=_encode(value,charset,opaque,key)
            changed.setdefault(owner,[]).append((start,end,encoded))
        replacements={}
        for physical,region in zip(script.index.strings,script.regions):
            if physical.owner not in changed:
                continue
            pieces,cursor=[],physical.start
            for start,end,encoded in sorted(changed[physical.owner]):
                pieces.extend([raw[cursor:start],encoded]);cursor=end
            pieces.append(raw[cursor:physical.start+region.used_bytes])
            replacements[physical.owner]=b''.join(pieces)
        try:
            result=core.append_strings(raw,script,replacements,check=self._check)
        except core.SC3Error as error:
            fail(error.code)
        _,fresh,_=_layout(result,configuration,self._check)
        expected=[(u.key,targets.get(u.key,u.source),u.speaker) for u in units if targets.get(u.key,u.source)!='']
        if [(u.key,u.source,u.speaker) for u in fresh]!=expected:
            fail('fresh_unit_identity_or_target')
        if _identity(document)!=captured:
            fail('snapshot_mutated_by_callback')
        return result
