# SPDX-License-Identifier: GPL-3.0-only
"""Exact stock actor routes. Never carry a label across a page or jump."""
from collections import deque
from collections.abc import Mapping
from functools import lru_cache
from hashlib import sha256
import json
from struct import unpack_from

from scriptneko.sdk import Document, Unit, FormatError
from plugins.vn_alicesoft_system4 import joint_ain_codec as base
from plugins.vn_alicesoft_system4.ain_speakers import WIDTH, SPEAKER_SHAPE, switch_targets
from .plugin import GuardedEvenicle, CONFIG


AIN_FORMAT = "resource_evenicle_msg1_percent:explicit-name-lines"
OPTIONS = {"variant": "exact-evenicle-steam-speaker-slots-v1"}
ADDITIONAL = ((7257, 34618), (7277, 34626), (2916, 34143), (2780, 34138))
RESERVED = frozenset(f"str-{value:06d}" for _, value in ADDITIONAL)
ADDITIONAL_SHA = "70c1985991cff61f225c9c06249dd01d1abfd474c679f6f0b09acc4d3581c29b"
# These exact native keys share an English label with another source actor.
SHARED = (28127,31454,28129,31271,28133,31351,31202,28141,30734,31218,30752,31417,
          30827,3306,31630,30924,31819,30938,31702,30943,31635,31200,31299,31593,
          31411,31835,31979,31869)


def require(ok):
    if not ok:
        raise FormatError('snapshot', 'The actor index differs from the supported Evenicle edition')


def actor_bytes(mapping):
    return json.dumps(mapping, sort_keys=True, separators=(',', ':')).encode('ascii')


def battle_header(raw):
    strings = base.locate(raw).strings
    extra = {strings[k].decode('cp932'): strings[v].decode('ascii') for k,v in ADDITIONAL}
    require(sha256(actor_bytes(extra)).hexdigest() == ADDITIONAL_SHA)
    names = base.read_names(raw) | extra
    require(len(names) == 199)
    labels = {strings[i].decode('cp932'): i for i in SHARED}
    body = actor_bytes({k: (v + ' #' + str(labels[k]) if k in labels else v) for k,v in names.items()})
    return body


@lru_cache(maxsize=1)
def assignment_map(code, switch_data, protected_strings):
    strings = protected_strings
    jumps = switch_targets(switch_data, 0)
    offset = 8
    for _ in range(254):
        kind, default, count = unpack_from('<III', switch_data, offset)
        offset += 12 + count * 8
    require(kind == 4 and count == 726 and default == 0xffffffff)
    names = {}
    disambiguate = {strings[k]: k for k in SHARED}
    for i in range(count):
        key, address = unpack_from('<II', switch_data, offset - (count-i)*8)
        opcode, output, ret = unpack_from('<HIH', code, address)
        require(opcode == 0x41 and ret == 0x2f and strings[key] and strings[output])
        name = strings[output].decode('ascii')
        if strings[key] in disambiguate:
            name += ' #' + str(disambiguate[strings[key]])
        names[strings[key]] = name
    require(len(names) == len(set(v.casefold() for v in names.values())) == 726)
    recent = deque(maxlen=8)
    index = 0
    message_sites = []
    while index < len(code):
        op, = unpack_from('<H', code, index)
        width = WIDTH[op]
        arg = unpack_from('<I', code, index + 2)[0] if width >= 6 else None
        if op in (0x2c, 0x2d, 0x2e):
            jumps.add(arg)
        if op == 0x59:
            message_sites.append((index, arg, tuple(recent)))
        recent.append((index, op, arg))
        index += width
    require(index == len(code) and strings[663].decode('cp932') == '／')
    labels = {}
    for address, number, run in message_sites:
        setup = run
        if number in (45644,45657):
            # Two explicit speech setups followed only by size and vibration controls.
            suffix = ((0, 2), (0x30,7123)) + (((0x30,7131),) if number == 45657 else ())
            require(tuple(r[1:] for r in run[-len(suffix):]) == suffix)
            setup = run[:-len(suffix)]
        elif len(run) >= 2 and run[-2][1] == 0x41 and run[-1][1:] == (0x30,4286):
            setup = run[:-2]
        setup = setup[-5:]
        who = None
        if (tuple(r[1] for r in setup) == SPEAKER_SHAPE and setup[-1][2] in base.AIN_CONFIG['speaker_functions']
                and address not in jumps and not any(p in jumps for p,_,_ in run if p > setup[0][0])):
            face, display = (strings[r[2]] for r in setup[:2])
            if not display:
                # The stock nameplate helper takes the portion between the first two fullwidth slashes.
                parts = face.decode('cp932').split('／')
                require(len(parts) in (5,6))
                display = parts[1].encode('cp932')
            require(display in names)
            who = names[display]
        elif (len(run) >= 2 and run[-2][1] == 0x59 and run[-1][1:] == (0x30,4208)
              and address not in jumps and not any(p in jumps for p,_,_ in run[-2:])):
            # MSG / R / MSG. SYS_R appends a newline in the current text model and log.
            who = labels.get(run[-2][2])
        elif number in (6580,6667,37563,50324,58960):
            # Three explicit AddC continuations and two inline substitutions in
            # the same message. Require an exact predecessor and every operand.
            suffix = {
                6580: ((4,None), (0,282), (0x46,None), (0x30,4216)),
                6667: ((4,None), (0,282), (0x46,None), (0x30,4216)),
                37563: ((0x30,4212), (0x30,4208)),
                50324: ((0x30,4208), (0x30,4212), (0x41,27163), (0x30,4286)),
                58960: ((0x30,4212), (0x41,29450), (0x30,4286)),
            }[number]
            series = run[-1-len(suffix):]
            require(tuple(r[1:] for r in series) == ((0x59,number-1),) + suffix)
            require(address not in jumps and not any(p in jumps for p,_,_ in series))
            who = labels.get(number-1)
            require(who)
        require(number not in labels)
        labels[number] = who
    return tuple((f'msg-{n:06d}', label) for n,label in labels.items() if label)


def speakers(native):
    size, = unpack_from('<I', native.body, 20)
    code = native.body[24:24+size]
    cfg = base.AIN_CONFIG
    switch_data = native.tail[cfg['switch_offset']:cfg['string_offset']]
    protected = tuple(b'' if i in base.ADMITTED_SET else s for i,s in enumerate(native.strings))
    return dict(assignment_map(code, switch_data, protected))


class ScriptActors:
    format_id, api_version, version = AIN_FORMAT, 1, '1.0.0'

    @staticmethod
    def validate_config(config):
        require(isinstance(config, Mapping) and dict(config) == OPTIONS)

    def parse(self, raw, config):
        self.validate_config(config)
        previous = GuardedEvenicle().parse(raw, CONFIG)
        battle_header(raw)
        found = speakers(base.locate(raw))
        units = []
        for u in previous.units:
            if u.key not in RESERVED:
                label = found.get(u.key)
                require(not u.speaker or label)
                units.append(Unit(u.key,u.source,speaker=label,order=len(units)))
        require(sum(bool(u.speaker) for u in units) == 53375)
        return Document(self.format_id, raw, tuple(units), previous.state)

    def render(self, document, translations, config):
        require(type(document) is Document and isinstance(translations, Mapping))
        old = self.parse(document.raw, config)
        require(document == old and document.state == old.state)
        changes = dict(translations)
        require(changes.keys() <= {u.key for u in old.units})
        engine = GuardedEvenicle()
        revised = engine.render(engine.parse(old.raw, CONFIG), changes, CONFIG)
        fresh = self.parse(revised, config)
        require([(u.key,u.speaker,u.source) for u in fresh.units] ==
                [(u.key,u.speaker,changes.get(u.key,u.source)) for u in old.units])
        return revised

