# SPDX-License-Identifier: GPL-3.0-only
"""Private CRM projection for shared bases and independent dependent images."""

from collections.abc import Mapping

from plugins.vn_circus_crx.dal_segno_crm_archive import SpriteArchive
from plugins.vn_circus_crx.dal_segno_crm_image import WRAPPER
from plugins.vn_dal_segno_base_crm.shared_base import base_slots
from plugins.vn_dal_segno_shared_crm.alias_archive import LEGACY,graph_pin,reject
from plugins.vn_dal_segno_shared_crm.detach_archive import DetachedOwnerArchive,VARIANT as OWNER_VARIANT
from scriptneko.sdk import ArchiveIndex,ArchiveMember


VARIANT = 'dal-segno-crxb-shared-and-independent-private-v1'


def ordinals(values):
    if (type(values) not in (list,tuple) or len(values)>512
            or any(type(value) is not int or not 0<=value<512 for value in values)
            or len(values)!=len(set(values))):
        reject('config','Expected distinct bounded CRM ordinals')
    return frozenset(values)


class MixedCrmArchive(DetachedOwnerArchive):
    codec_id = 'vn_dal_segno_base_crm:mixed-shared-and-independent-archive'

    @staticmethod
    def layout_config(config):
        if (not isinstance(config,Mapping) or config.keys()!={'variant','shared','editable','aliases','owners','graph'}
                or config['variant']!=VARIANT):
            reject('config','Select an exact mixed Dal Segno CRM graph')
        shared = ordinals(config['shared'])
        editable = ordinals(config['editable'])
        graph = config['graph']
        if (not shared or shared & editable or type(graph) is not str or len(graph)!=64
                or any(c not in '0123456789abcdef' for c in graph)):
            reject('config','Shared and independently editable CRM roles must be distinct and pinned')
        if config['aliases']:
            derived = {key:value for key,value in config.items() if key!='shared'} | {'variant':OWNER_VARIANT}
            aliases, editable, _, owners = DetachedOwnerArchive.layout_config(derived)
            if shared & (aliases.keys() | owners.keys()):
                reject('config','Shared CRM bases cannot also be aliases or delta owners')
        else:
            if ordinals(config['aliases']) or ordinals(config['owners']):
                reject('config','An alias-free CRM must have empty alias and owner lists')
            aliases, owners = {}, {}
        return aliases, editable | shared, graph, owners

    @staticmethod
    def validate_config(config):
        MixedCrmArchive.layout_config(config)

    def inspect(self, source, config):
        aliases,editable,graph,owners = self.layout_config(config)
        initial = self.legacy.inspect(source,LEGACY)
        native = initial.state
        shared = ordinals(config['shared'])
        if base_slots(native)!=shared or graph_pin(source,native,aliases,editable,owners)!=graph:
            reject('graph','The mixed CRM graph differs from its admitted stock descriptors')
        eligible = editable | aliases.keys() | owners.keys()
        members = []
        for old,slot in zip(initial.members,native.slots,strict=True):
            ordinal = slot.ordinal
            enabled = ordinal in eligible
            if ordinal in aliases or ordinal in owners:
                delta = native.slots[slot.delta] if slot.delta is not None else slot
                native_size = WRAPPER.size+native.slots[slot.base].extent+delta.extent-32
            elif ordinal in shared:
                native_size = WRAPPER.size+slot.extent
            elif ordinal in editable:
                if not old.state:
                    reject('graph','An independently editable CRM member gained a native dependent')
                native_size = old.size
            else:
                native_size = slot.extent
            members.append(ArchiveMember(old.key,('editable/' if enabled else 'linked/')+slot.name,native_size,enabled))
        return ArchiveIndex(self.codec_id,tuple(members),native)

    def detach_dependents(self, source, native, choices):
        if any(slot.base in choices and (slot.ordinal in choices or slot.delta in choices) for slot in native.slots):
            reject('conflict','Edit a shared base or a dependent sprite in a native export, separately')
        super().detach_dependents(source,native,choices)


def configuration(source, base, separate):
    from plugins.vn_dal_segno_base_crm.shared_base import SharedBaseArchive

    source_native = SharedBaseArchive().inspect(source,base).state
    if separate['variant']==OWNER_VARIANT:
        DetachedOwnerArchive().inspect(source,separate)
        aliases, editable, _, owners = DetachedOwnerArchive.layout_config(separate)
    else:
        stock = SpriteArchive().inspect(source,separate)
        aliases, owners = {}, {}
        editable = {slot.ordinal for slot,member in zip(stock.state.slots,stock.members,strict=True) if member.state}
    shared = base_slots(source_native)
    return dict(variant=VARIANT,shared=sorted(shared),editable=sorted(editable),
                aliases=[list(pair) for pair in sorted(aliases.items())],owners=[list(pair) for pair in sorted(owners.items())],
                graph=graph_pin(source,source_native,aliases,editable | shared,owners))
