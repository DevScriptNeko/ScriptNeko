# SPDX-License-Identifier: GPL-3.0-only
"""Keep exact negative literal actor operands as editor character metadata."""

from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
import json

from .archive import exact, fail, index_directory
from .extended_archive import CfsiExtendedActorArchive
from .negative_actor_witnesses import WITNESSES
from .rtz import ENVELOPE, MAX_INFLATED, actor_names


ID = 'vn_zero_escape_cfsi:en-negative-literal-actors-archive'
VARIANT = 'ztd-cfsi-en-negative-literal-actors-v1'


class CfsiNegativeLiteralActorArchive(CfsiExtendedActorArchive):
    codec_id = ID

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the audited Zero Time Dilemma English actor projection')

    def project(self, source):
        entries, base, state, prefixes, _ = super().project(source)
        sources = {entry.name:entry for entry in entries}
        roster = actor_names(sources)
        for scene, (event_name, event_pin, roles) in WITNESSES.items():
            file = sources.get(event_name)
            table = f'locale/{scene}.bin'
            if file is None or file.size > MAX_INFLATED or table not in prefixes:
                fail('conflict', 'A reviewed native event or subtitle table is missing')
            source.seek(base + file.offset)
            if sha256(exact(source, file.size)).hexdigest() != event_pin:
                fail('conflict', 'A reviewed native actor event differs')
            existing = json.loads(prefixes[table][len(ENVELOPE)+4:])
            for subtitle, slot in roles:
                key = str(subtitle)
                if key in existing or slot not in roster:
                    fail('conflict', 'The reviewed native actor link overlaps or lost its roster label')
                existing[key] = roster[slot]
            payload = json.dumps(existing, sort_keys=True, separators=(',', ':')).encode('ascii')
            prefixes[table] = ENVELOPE + len(payload).to_bytes(4, 'little') + payload
        index = replace(index_directory(entries, state, prefixes), codec_id=ID)
        return entries, base, state, prefixes, index
