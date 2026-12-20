# SPDX-License-Identifier: GPL-3.0-only
"""Isolated carrier binding for joint Evenicle AIN text and synchronized EX speech."""
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError
from .afa2 import aliases, size, write
from .ain6 import plain
from .evenicle_battle_actors_union import (
    AIN, AIN_LIMIT, EXTF, EXTF_LIMIT, CONFIG as BATTLE, EvenicleBattleActors, EvenicleBattleActorText, Snapshot,
    bounded, encode_names, equivalent_text,
)

from .joint_ain_codec import CONFIG as JOINT, EvenicleJointAin, build, locate, read_names


ID='vn_alicesoft_system4:evenicle-ain-extf-battle-and-independent-dictionary'
CONFIG={'variant':'evenicle-steam-ain-joint-648-extf-actors-v1'}


class EvenicleJointPackage(EvenicleBattleActors):
    codec_id=ID

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise GameAssetError('config','Select the proven joint AIN and EXTF dictionary profile')

    def inputs(self,sources,config,context):
        self.validate_context(config,context=context)
        if set(sources)!={AIN,EXTF}:
            raise GameAssetError('sources','Expected both original Evenicle joint sources')
        ain,ext=bounded(sources[AIN],AIN_LIMIT),bounded(sources[EXTF],EXTF_LIMIT+32)
        try:
            metadata=encode_names(read_names(ain))
            EvenicleBattleActorText().parse(metadata+ext,BATTLE)
        except FormatError as error:
            raise GameAssetError('variant',str(error)) from error
        identity=Snapshot(tuple(sha256(raw).hexdigest() for raw in (ain,ext)),metadata,
            (context.source_locale,context.target_locale))
        members=(ArchiveMember(AIN,AIN,len(ain)),ArchiveMember(EXTF,EXTF,len(metadata)+len(ext)))
        return ArchiveIndex(self.codec_id,members,identity),{AIN:ain,EXTF:ext}

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        if not isinstance(replacements,Mapping) or AIN not in replacements:
            return super().rebuild(sources,index,replacements,outputs,config,context=context)
        index,blobs=self.stable(sources,index,config,context)
        if set(outputs)!={AIN,EXTF} or set(replacements)-{AIN,EXTF}:
            raise GameAssetError('mapping','Expected known joint Evenicle sources and outputs')
        streams=[*sources.values(),*outputs.values(),*replacements.values()]
        if any(size(out) for out in outputs.values()) or any(
                aliases(a,b) for i,a in enumerate(streams) for b in streams[i+1:]):
            raise GameAssetError('streams','Use disjoint Evenicle source and output streams')
        proposed=bounded(replacements[AIN],AIN_LIMIT)
        try:
            equivalent_text(EvenicleJointAin(),blobs[AIN],proposed,JOINT)
            if encode_names(read_names(proposed))!=index.state.metadata:
                raise FormatError('metadata','A protected Evenicle actor slot changed')
            normalized=build(proposed,locate(blobs[AIN]).strings)
            if plain(normalized)==plain(blobs[AIN]):
                normalized=blobs[AIN]
        except FormatError as error:
            raise GameAssetError('metadata',str(error)) from error
        # The existing transport owns EXTF metadata and canonical message
        # export. Restore the original dictionary for that validation only.
        revisions=dict(replacements)
        revisions[AIN]=BytesIO(normalized)
        temporary={AIN:BytesIO(),EXTF:BytesIO()}
        super().rebuild(sources,index,revisions,temporary,config,context=context)
        if temporary[AIN].getvalue()!=normalized:
            raise GameAssetError('metadata','Existing Evenicle message validation changed output')
        write(outputs[AIN],proposed)
        write(outputs[EXTF],temporary[EXTF].getvalue())
