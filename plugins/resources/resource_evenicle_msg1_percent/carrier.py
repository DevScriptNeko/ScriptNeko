# SPDX-License-Identifier: GPL-3.0-only
"""Extend the canonical Evenicle pair validator with the qualified percent rows."""

from collections.abc import Mapping
from io import BytesIO

from plugins.vn_alicesoft_system4.afa2 import aliases,size,write
from plugins.vn_alicesoft_system4.evenicle_battle_actors_union import (
    AIN,AIN_LIMIT,EXTF,bounded,encode_names,equivalent_text,
)
from plugins.vn_alicesoft_system4.joint_ain_codec import CONFIG as JOINT,EvenicleJointAin,read_names
from plugins.vn_alicesoft_system4.joint_ain_package import EvenicleJointPackage
from scriptneko.sdk import FormatError,GameAssetError

from .plugin import CONFIG,GuardedEvenicle,PROTECTED

PACKAGE = 'resource_evenicle_msg1_percent:evenicle-guarded-package'
PACKAGE_CONFIG = {'variant':'evenicle-steam-guarded-msg1-paired-ex-v1'}


class GuardedEveniclePackage(EvenicleJointPackage):
    codec_id = PACKAGE

    def validate_config(self,config):
        if not isinstance(config,Mapping) or config!=PACKAGE_CONFIG:
            raise GameAssetError('config','Select exact Evenicle protected message pair support')

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        if not isinstance(replacements,Mapping) or AIN not in replacements:
            return super().rebuild(sources,index,replacements,outputs,config,context=context)
        current,blobs = self.stable(sources,index,config,context)
        if set(outputs)!={AIN,EXTF} or set(replacements)-{AIN,EXTF}:
            raise GameAssetError('mapping','Expected known joint Evenicle replacement paths')
        streams = [*sources.values(),*outputs.values(),*replacements.values()]
        if any(size(out) for out in outputs.values()) or any(
                aliases(a,b) for i,a in enumerate(streams) for b in streams[i+1:]):
            raise GameAssetError('streams','Use disjoint Evenicle source and output streams')
        proposed = bounded(replacements[AIN],AIN_LIMIT)
        try:
            codec = GuardedEvenicle()
            equivalent_text(codec,blobs[AIN],proposed,CONFIG)
            if encode_names(read_names(proposed))!=current.state.metadata:
                raise FormatError('metadata','A protected Evenicle actor slot changed')
            old = codec.parse(blobs[AIN],CONFIG)
            revised = codec.parse(proposed,CONFIG)
            plain_changes = {after.key:after.source for before,after in zip(old.units,revised.units,strict=True)
                             if after.key not in PROTECTED and before.source!=after.source}
            parent = EvenicleJointAin()
            canonical_parent = parent.render(parent.parse(blobs[AIN],JOINT),plain_changes,JOINT)
        except FormatError as error:
            raise GameAssetError('metadata',str(error)) from error
        prepared = dict(replacements)
        prepared[AIN] = BytesIO(canonical_parent)
        temporary = {AIN:BytesIO(),EXTF:BytesIO()}
        super().rebuild(sources,index,prepared,temporary,config,context=context)
        if temporary[AIN].getvalue()!=canonical_parent:
            raise GameAssetError('metadata','Canonical Evenicle pair changed its baseline message representation')
        self.stable(sources,index,config,context)
        write(outputs[AIN],proposed)
        write(outputs[EXTF],temporary[EXTF].getvalue())
