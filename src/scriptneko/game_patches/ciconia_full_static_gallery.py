# SPDX-License-Identifier: GPL-3.0-only
"""Encode only admitted appended still images relative to the exact stock NSA."""

from struct import pack_into

from plugins.vn_ponscripter.opaque_stored import NSAStoredBytesCodec
from scriptneko.game_assets.contracts import profile_from_dict
from scriptneko.game_assets.workspace import _binding
from scriptneko.game_patches import ciconia_reviewed_ui_stock, delta_shifted_xor
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import require
from scriptneko.sdk import GameAssetError


PROFILE = ('profile_ciconia_phase1_localization:manual-en-combined-static-gallery-and-reviewed-ui','1.19.0')
FILES = frozenset(('arc.nsa','arc1.nsa','arc2.nsa','pscript.dat'))


def applies(profile):
    return (profile.get('profile_id'),profile.get('version'))==PROFILE


def permit_nsa(original, target, spec, check):
    codec = NSAStoredBytesCodec()
    try:
        before, after = (codec.inspect(stream,spec.archive.config) for stream in (original,target))
    except GameAssetError as error:
        raise PatchError('invalid_outputs') from error
    old, new = before.state, after.state
    require(old.base==new.base and old.size<new.size and len(before.members)==len(after.members),'invalid_outputs')
    metadata = bytearray(old.metadata)
    expected_offset = old.size
    for stock, revised in zip(before.members,after.members,strict=True):
        check()
        require((stock.key,stock.name)==(revised.key,revised.name),'invalid_outputs')
        if stock.state==revised.state:
            continue
        rule = _binding(stock, spec.rules)
        require(rule is not None and rule.kind=='image' and stock.state.raw_supported and revised.state.raw_supported
                and stock.state.method==revised.state.method==0 and stock.state.fields_at==revised.state.fields_at
                and revised.state.offset==expected_offset and 0<revised.state.stored==revised.state.original,
                'invalid_outputs')
        slot = revised.state
        pack_into('>III',metadata,slot.fields_at,slot.offset-old.base,slot.stored,slot.original)
        expected_offset += slot.stored
    require(bytes(metadata)==new.metadata and expected_offset==new.size,'invalid_outputs')
    return old, new


def write(profile, item, original, target, destination, checkpoint=None):
    check = checkpoint or (lambda:None)
    name = item['name']
    require(applies(profile) and name==item['path'] and name in FILES,'invalid_outputs')
    if name=='pscript.dat':
        old = ciconia_reviewed_ui_stock.TRIPLE_OPENING_PROFILE
        return ciconia_reviewed_ui_stock.write(dict(profile,profile_id=old[0],version=old[1]),
            item,original,target,destination,check)
    specs = [source for source in profile_from_dict(profile).sources if source.name==name]
    require(len(specs)==1,'invalid_outputs')
    spec, = specs
    require(item['original']['sha256']==spec.sha256 and spec.archive.codec_id==NSAStoredBytesCodec.codec_id,
            'source_changed')
    old, new = permit_nsa(original,target,spec,check)
    require((old.size,new.size)==(item['original']['size'],item['output']['size']),'invalid_outputs')
    # The entire original archive body must still occupy its exact physical range.
    # The stock-relative encoder checks each included source/target byte while encoding.
    unchanged = [(old.base,old.base,old.size-old.base)]
    proof = delta_shifted_xor.encode(original,target,destination,old.size,new.size,unchanged,check)
    require((proof['original_sha256'],proof['output_sha256'],proof['literal_bytes'])==
            (spec.sha256,item['output']['sha256'],0),'output_changed')
    return proof
