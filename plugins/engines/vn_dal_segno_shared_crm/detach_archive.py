# SPDX-License-Identifier: GPL-3.0-only
"""Edit direct shared deltas by retaining their old pixels in every dependent alias."""
from collections.abc import Mapping
from hashlib import sha256

from plugins.vn_circus_crx.dal_segno_crm_archive import SpriteArchive
from plugins.vn_circus_crx.ending_pck import read

from .alias_archive import LEGACY, VARIANT as ALIAS, CopiedAliasArchive, facts, graph_pin, initial_config, reject


CODEC = 'vn_dal_segno_shared_crm:detached-shared-delta-archive'
VARIANT = 'dal-segno-crxb-detached-owner-delta-v1'


class DetachedOwnerArchive(CopiedAliasArchive):
    codec_id = CODEC

    @staticmethod
    def validate_config(config):
        DetachedOwnerArchive.layout_config(config)

    @staticmethod
    def layout_config(config):
        if not isinstance(config, Mapping) or set(config) != {'variant', 'aliases', 'editable', 'graph', 'owners'} or config['variant'] != VARIANT:
            reject('config', 'Select an exact Dal Segno detachable shared sprite graph')
        reduced = {**config, 'variant': ALIAS}
        entries = reduced.pop('owners')
        aliases, editable, graph = facts(reduced)
        if (type(entries) not in (list, tuple) or len(entries) > 512 or any(type(pair) not in (list, tuple)
                or len(pair) != 2 or type(pair[0]) is not int or type(pair[1]) is not str or len(pair[1]) != 64
                or any(ch not in '0123456789abcdef' for ch in pair[1]) for pair in entries)):
            reject('config', 'Detached sprite owners require exact original delta witnesses')
        owners = dict(entries)
        if len(owners) != len(entries) or set(owners) != set(aliases.values()):
            reject('config', 'The native shared owner roster differs from the pinned aliases')
        return aliases, editable, graph, owners

    def detach_dependents(self, source, native, choices):
        for slot in native.slots:
            self.check()
            if slot.delta in choices and slot.ordinal not in choices:
                owner = native.slots[slot.delta]
                choices[slot.ordinal] = read(source, slot.offset, 32) + read(source, owner.offset + 32, owner.extent - 32)


def owner_config(source):
    config = initial_config(source)
    native = SpriteArchive().inspect(source, LEGACY).state
    pairs = dict(config['aliases'])
    owners = {}
    for n in sorted(set(pairs.values())):
        slot = native.slots[n]
        owners[n] = sha256(read(source, slot.offset + 32, slot.extent - 32)).hexdigest()
    return {**config, 'variant': VARIANT, 'owners': [list(item) for item in owners.items()],
            'graph': graph_pin(source, native, pairs, config['editable'], owners)}
