# SPDX-License-Identifier: GPL-3.0-only
"""Compute exact expected digest for stock CRM dependents of an edited shared base."""

from hashlib import sha256

from plugins.vn_circus_crx.dal_segno_crm_image import MAX_FRAME_BYTES, WRAPPER, unwrap
from scriptneko.sdk import GameAssetError

from plugins.vn_dal_segno_base_crm.mixed_crm_archive import MixedCrmArchive, ordinals


def derived_members(spec, index, changed):
    if (spec.archive.codec_id, spec.archive.version) != (MixedCrmArchive.codec_id, MixedCrmArchive.version):
        return {}, {}
    shared = ordinals(spec.archive.config['shared'])
    replacements = {}
    for ordinal in shared:
        key = f'sprite-{ordinal:03d}'
        path = changed.get(key)
        if path is None:
            continue
        with path.open('rb') as edited:
            raw = edited.read(MAX_FRAME_BYTES+1)
        if len(raw) > MAX_FRAME_BYTES:
            raise GameAssetError('export_verify', 'Shared CRM base exceeds its admitted extent')
        base, delta = unwrap(raw)
        if delta:
            raise GameAssetError('export_verify', 'Shared CRM base has an unexpected native delta')
        replacements[ordinal] = base
    dependent = {member.key:slot.base for member,slot in zip(index.members,index.state.slots,strict=True)
                 if member.state and slot.base in replacements and member.key not in changed}
    return dependent, replacements


def native_expected(member, raw, dependent, replacements):
    base = dependent.get(member.key)
    if base is None:
        return sha256(raw).hexdigest(), len(raw)
    _, delta = unwrap(raw)
    if not delta:
        raise GameAssetError('export_verify', 'Editable CRM dependent lacks its native difference', member.name)
    wrapped = replacements[base]
    digest = sha256(WRAPPER.pack(b'DSC1', len(wrapped), len(delta)))
    digest.update(wrapped)
    digest.update(delta)
    return digest.hexdigest(), WRAPPER.size+len(wrapped)+len(delta)
