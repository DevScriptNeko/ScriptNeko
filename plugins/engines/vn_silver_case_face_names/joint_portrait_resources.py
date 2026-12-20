# SPDX-License-Identifier: GPL-3.0-only
"""Keep the verified Silver Case root package and add locale-specific portrait names."""

from plugins.vn_unity_container.archive import _aliases, _write
from plugins.vn_unity_container.freeze import configuration, mapping
from plugins.vn_unity_container.grasshopper_native import GrasshopperSerialized
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from . import japanese_portrait_names as ja
from .joint_face_resources import ASSET, SilverCaseFaceResources


PACKAGE='vn_silver_case_face_names:silver-core-ui-and-localized-portrait-names'


class PortraitWritePlan(GrasshopperSerialized):
    """Capture the validated native changes before the parent emits the resource group."""

    def __init__(self, cancellation):
        super().__init__(cancellation)
        self.changes={}

    def rebuild(self, source, index, replacements, output, config):
        self.checked(source,index,config)
        if output is not self or len(replacements)>14:
            raise GameAssetError('identity','The Japanese portrait write plan exceeds its exact component scope')
        capture={}
        for key,stream in replacements.items():
            member=index.member(key)
            raw=stream.getvalue()
            if member.state.path_id not in ja.PATHS or len(raw)>64*1024:
                raise GameAssetError('identity','The Japanese portrait change no longer matches an exact native component')
            capture[key]=raw
        self.changes=capture


class SilverCasePortraitResources(SilverCaseFaceResources):
    codec_id=PACKAGE

    def inspect(self, sources, config, *, context):
        index=super().inspect(sources,config,context=context)
        if context.source_locale!='ja':
            return index
        portrait=ja.SilverCaseJapanesePortraitArchive()
        portrait.native=self.serialized
        state=portrait.inspect(sources[ASSET],ja.CONFIG).state
        if any(member.key==ja.KEY or member.name==ja.NAME for member in index.members):
            raise GameAssetError('identity','Japanese portrait names overlap the original resource package')
        member=ArchiveMember(ja.KEY,ja.NAME,len(state.payload),state)
        return ArchiveIndex(self.codec_id,index.members+(member,),index.state)

    def project(self, sources, member, output):
        if type(member.state) is ja.State:
            _write(output,member.state.payload)
        else:
            super().project(sources,member,output)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        try:
            sources,outputs=mapping(sources,2),mapping(outputs,2)
            replacements=dict(mapping(replacements))
            config=configuration(config)
        except ValueError as error:
            raise GameAssetError('mapping','The Japanese portrait resource inputs cannot be captured') from error
        if ja.KEY not in replacements:
            return super().rebuild(sources,index,replacements,outputs,config,context=context)
        fresh=self.checked(sources,index,config,context)
        fresh.member(ja.KEY)
        incoming=replacements.pop(ja.KEY)
        if set(outputs)!=set(sources) or any(_aliases(out,src) for out in outputs.values() for src in sources.values()):
            raise GameAssetError('stream','Portrait resource output must be a complete independent pair')
        if any(_aliases(incoming,stream) for stream in (*sources.values(),*outputs.values())):
            raise GameAssetError('stream','The Japanese portrait edit requires an independent stream')
        planner=PortraitWritePlan(self.serialized.cancellation)
        portrait=ja.SilverCaseJapanesePortraitArchive()
        portrait.native=planner
        own=portrait.inspect(sources[ASSET],ja.CONFIG)
        if own.state != fresh.member(ja.KEY).state:
            raise GameAssetError('conflict','The Japanese portrait roster changed before export')
        portrait.rebuild(sources[ASSET],own,{ja.KEY:incoming},planner,ja.CONFIG)
        if not planner.changes:
            return super().rebuild(sources,fresh,replacements,outputs,config,context=context)
        projected=self.face_projection(sources,fresh.state.asset_index,planner.changes)
        after=self.inspect(projected,config,context=context)
        super().rebuild(projected,after,replacements,outputs,config,context=context)
        self.checked(sources,fresh,config,context)
