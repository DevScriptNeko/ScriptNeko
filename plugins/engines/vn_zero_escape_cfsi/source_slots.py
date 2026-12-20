# SPDX-License-Identifier: GPL-3.0-only
"""Retain native slot identifiers as labels without inventing personal names."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import json

from .archive import exact, fail, index_directory
from .dialogue import ZtdSubtitles, VARIANT as TEXT_VARIANT
from .flow_fallback import CfsiConditionalActors, quest_roles
from .rtz import actor_names, ENVELOPE, MAX_INFLATED, subtitle_calls

# Each admitted module is from the exact profile edition.
PINS = {'event/s21yq1_avn.rtz': ('eeed28926f1e00e88a42317fd1b4f0f04cfafce4d30f0f99c293d8d52f9a3b4b', 34), 'event/s21zd2_avn.rtz': ('b95d805d4bbdbb4e4f5e4ce0469e27bf0100da54ed1e8d1bd1be763ef5cc6da2', 9), 'event/s21zd2_que.rtz': ('9d172a5a040cfd5ade70c5f01a230521c96a16e7aa287a540684486facf1991b', 24), 'event/s23xc1_avn.rtz': ('aeb8f7a8c94f27e3e9770fd6aee8852d05acf644dfe36dc19fb70d91fcef37eb', 17), 'event/s23yq1_avn.rtz': ('a79c168b52e4e46adebfee8e08cb5a58f30c4d63dc18974f914dee6c656c08b5', 4), 'event/s23yq2_avn.rtz': ('d4e115a43d7fcc58a85adf207564b2ca8b885530b758ad600dea0a1d99e450c3', 13), 'event/s31yq1_avn.rtz': ('6f104570707b0fb5ef1e7e556ad45d28c24e6c2c6ac1ac251d452abaf45f83f7', 20), 'event/s32xc1_avn.rtz': ('5db9b977a00f1cbe14bf47b0a1d8e5c47e050425635a2bacf4a095ed6e88500b', 5), 'event/s32xc2_avn.rtz': ('1b83488dd2bffbafd691fcdd17f23bbd52c5885b50aa3e567d3b688f53ba32b8', 7), 'event/s33yq1_avn.rtz': ('22d82204e87e518f7f9aea3eeefa8b5f1d589914c3f43db1424ec283a71aeb7d', 6)}
MINI = {'minigame/m040_minigame02.rtz': ('647f0a44ff708f9ef717ab5c80fce29413a085d1a2ed8834a7628bb3741c30a6', 's32xc3', 'e8a915a5f5519befa511148ea9da7c081ed3b3e279b9ee9f2e04a954bd7e4461', 73), 'minigame/m110_minigame05.rtz': ('bf6b9b8879656f1736acfc030fbd12da87027ee352abe3574438bf21cc931323', 's21zd2', 'f44896ca4faa8f79268667776e5e0f40be1315618990c48006ac0503d767205e', 39), 'minigame/m110_minigame06.rtz': ('ac9140ba511b2307300ef1a1a83fdf7fb687a71bc5f27e04daea4ae25a6f01e5', 's21zd2', 'f44896ca4faa8f79268667776e5e0f40be1315618990c48006ac0503d767205e', 17), 'minigame/m110_minigame07.rtz': ('0043d1013f82abd28e1dbea364bcab54c30acc9fcf33b7cb39b925a07b29b4b8', 's21zd2', 'f44896ca4faa8f79268667776e5e0f40be1315618990c48006ac0503d767205e', 34), 'minigame/m110_minigame08.rtz': ('9113a2b677ba486c3d38664dac089b4005e6c4dd8e987e904f61e588ac5bec5b', 's21zd2', 'f44896ca4faa8f79268667776e5e0f40be1315618990c48006ac0503d767205e', 17)}
NATIVE_SLOTS = frozenset((14,15,16,17,18,20,21,22,23,24,26,27,28))


class CfsiSourceSlots(CfsiConditionalActors):
    codec_id = 'vn_zero_escape_cfsi:en-source-slots-archive'

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': 'ztd-cfsi-en-source-slots-v1'}:
            fail('config', 'Select the English source-slot projection')

    def project(self, source):
        entries, base, state, prefixes, _ = super().project(source)
        by_name = {item.name: item for item in entries}

        def read(name):
            item = by_name.get(name)
            if item is None or item.size > MAX_INFLATED:
                fail('edition', 'Missing or oversized source-slot member')
            source.seek(base + item.offset)
            return exact(source, item.size)

        for module, (pin, expected) in PINS.items():
            raw = read(module)
            if sha256(raw).hexdigest() != pin:
                fail('edition', 'The source-slot script differs from the verified edition')
            table = 'locale/' + module[6:12] + '.bin'
            if table not in prefixes:
                fail('edition', 'Missing subtitle table for source slots')
            doc = ZtdSubtitles().parse(read(table), {'variant': TEXT_VARIANT})
            keys = {int(unit.key.split('-')[1]) for unit in doc.units}
            names = json.loads(prefixes[table][len(ENVELOPE)+4:])
            references = quest_roles(raw, NATIVE_SLOTS).items() if module.endswith('_que.rtz') else subtitle_calls(raw)
            assigned = {}
            for key, slot in references:
                if key in keys and assigned.setdefault(key, slot) != slot:
                    fail('conflict', 'Conflicting source slots')
            admitted = {key:slot for key,slot in assigned.items() if slot in NATIVE_SLOTS}
            if len(admitted) != expected:
                fail('conflict', 'Source slot count differs from the verified scope')
            for key, slot in admitted.items():
                if str(key) in names:
                    fail('conflict', 'Cannot overwrite a previously linked character')
                names[str(key)] = f'RTZ slot {slot}'
            payload = json.dumps(names, sort_keys=True, separators=(',', ':')).encode('ascii')
            prefixes[table] = ENVELOPE + len(payload).to_bytes(4, 'little') + payload
        roster = actor_names(by_name)
        extra = {}
        for module, (pin, scene, event_pin, count) in MINI.items():
            raw = read(module)
            if sha256(raw).hexdigest() != pin or sha256(read('event/' + scene + '.rtz')).hexdigest() != event_pin:
                fail('edition', 'A minigame or associated event has changed')
            calls = quest_roles(raw, set(roster) | NATIVE_SLOTS)
            if len(calls) != count:
                fail('conflict', 'Minigame role count differs from the verified scope')
            table = f'locale/{scene}.bin'
            merged = extra.setdefault(table, {})
            for key, slot in calls.items():
                if merged.setdefault(key, slot) != slot:
                    fail('conflict', 'Conflicting minigame slot IDs')
        added, overlap = 0, 0
        for table, records in extra.items():
            doc = ZtdSubtitles().parse(read(table), {'variant': TEXT_VARIANT})
            keys = {int(unit.key.split('-')[1]) for unit in doc.units}
            if not set(records) <= keys or table not in prefixes:
                fail('conflict', 'Missing minigame caption')
            names = json.loads(prefixes[table][len(ENVELOPE)+4:])
            for key, slot in records.items():
                label = roster.get(slot, f'RTZ slot {slot}')
                if str(key) in names:
                    if names[str(key)] != label:
                        fail('conflict', 'Conflicting minigame role')
                    overlap += 1
                else:
                    added += 1
                names[str(key)] = label
            payload = json.dumps(names, sort_keys=True, separators=(',', ':')).encode('ascii')
            prefixes[table] = ENVELOPE + len(payload).to_bytes(4, 'little') + payload
        if (added, overlap) != (176, 1):
            fail('conflict', 'Minigame role coverage changed')
        return entries, base, state, prefixes, replace(index_directory(entries, state, prefixes), codec_id=self.codec_id)
