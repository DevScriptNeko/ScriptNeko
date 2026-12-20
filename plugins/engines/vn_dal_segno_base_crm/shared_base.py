# SPDX-License-Identifier: GPL-3.0-only
"""Edit shared CRM bases with explicit propagation to every native dependent."""

from collections.abc import Mapping

from plugins.vn_circus_crx.dal_segno_crm_archive import SpriteArchive
from plugins.vn_circus_crx.dal_segno_crm_image import WRAPPER
from plugins.vn_dal_segno_shared_crm.alias_archive import LEGACY, graph_pin, reject
from scriptneko.sdk import ArchiveIndex, ArchiveMember


CODEC = 'vn_dal_segno_base_crm:shared-base-archive'
VARIANT = 'dal-segno-crxb-shared-base-raster-v1'


def base_slots(state):
    return frozenset(slot.base for slot in state.slots if slot.base is not None)


def layout(config):
    if not isinstance(config, Mapping) or set(config) != {'variant', 'bases', 'graph'} or config['variant'] != VARIANT:
        reject('config', 'Select an exact Dal Segno shared base sprite graph')
    bases, graph = config['bases'], config['graph']
    if (type(bases) not in (list, tuple) or not 1 <= len(bases) <= 512
            or any(type(slot) is not int or not 0 <= slot < 512 for slot in bases)
            or len(set(bases)) != len(bases)
            or type(graph) is not str or len(graph) != 64
            or any(ch not in '0123456789abcdef' for ch in graph)):
        reject('config', 'Shared sprites require a bounded native base roster and graph pin')
    return frozenset(bases), graph


def base_config(source):
    native = SpriteArchive().inspect(source, LEGACY).state
    bases = sorted(base_slots(native))
    return {'variant': VARIANT, 'bases': bases, 'graph': graph_pin(source, native, {}, bases)}


class SharedBaseArchive(SpriteArchive):
    codec_id = CODEC

    def __init__(self, check=lambda: None):
        super().__init__(check)
        self.legacy = SpriteArchive(check)

    @staticmethod
    def validate_config(config):
        layout(config)

    def inspect(self, source, config):
        bases, expected = layout(config)
        normal = self.legacy.inspect(source, LEGACY)
        native = normal.state
        if bases != base_slots(native) or graph_pin(source, native, {}, bases) != expected:
            reject('graph', 'The shared base sprite roster or surrounding native graph changed')

        members = []
        for member, slot in zip(normal.members, native.slots, strict=True):
            shared = slot.ordinal in bases
            name = ('editable/' if shared else 'linked/') + slot.name
            amount = slot.extent + WRAPPER.size if shared else slot.extent
            members.append(ArchiveMember(member.key, name, amount, state=shared))
        return ArchiveIndex(self.codec_id, tuple(members), native)
