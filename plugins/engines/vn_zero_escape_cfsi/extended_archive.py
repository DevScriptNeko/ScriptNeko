# SPDX-License-Identifier: GPL-3.0-only
"""Project independently qualified English RTZ actor roles without changing stock events."""
from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import json

from scriptneko.sdk import ArchiveIndex

from .archive import CfsiArchive, exact, fail, index_directory, projected_index
from .extended_actor_scope import WITNESSES
from .rtz import ENVELOPE, EVENT, MAX_INFLATED, actor_names

ID = 'vn_zero_escape_cfsi:en-extended-actors-archive'
VARIANT = 'ztd-cfsi-en-extended-actors-v1'


class CfsiExtendedActorArchive(CfsiArchive):
    codec_id = ID

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the exact ZTD English extended actor adapter')

    def project(self, source):
        entries, base, state, prefixes = projected_index(source)
        slots = {slot.name: slot for slot in entries}
        roster = actor_names(slots)
        for module, (digest, roles) in WITNESSES.items():
            event = slots.get(module)
            table = f'locale/{EVENT.fullmatch(module)[1]}.bin'
            if event is None or event.size > MAX_INFLATED or table not in prefixes:
                fail('conflict', 'An audited ZTD event or English subtitle table is missing')
            source.seek(base + event.offset)
            if sha256(exact(source, event.size)).hexdigest() != digest:
                fail('conflict', 'An audited source event changed')
            prefix = prefixes[table]
            names = json.loads(prefix[len(ENVELOPE) + 4:])
            for subtitle, actor in roles:
                ident = str(subtitle)
                if ident in names or actor not in roster:
                    fail('conflict', 'An audited source role overlaps or lacks a unique actor')
                names[ident] = roster[actor]
            payload = json.dumps(names, sort_keys=True, separators=(',', ':')).encode('ascii')
            prefixes[table] = ENVELOPE + len(payload).to_bytes(4, 'little') + payload
        index = replace(index_directory(entries, state, prefixes), codec_id=ID)
        return entries, base, state, prefixes, index

    def inspect(self, source, config):
        self.validate_config(config)
        return self.project(source)[-1]

    def checked(self, source, index, config):
        self.validate_config(config)
        entries, base, state, prefixes, fresh = self.project(source)
        if type(index) is not ArchiveIndex or fresh != index or fresh.state != index.state:
            fail('conflict', 'CFSI directory changed after inspection')
        slots = dict(zip((member.key for member in fresh.members), entries, strict=True))
        return slots, base, state, prefixes
