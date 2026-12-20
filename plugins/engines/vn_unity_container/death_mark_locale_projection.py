# SPDX-License-Identifier: GPL-3.0-only
"""Locale-selected Death Mark II database package. Native table IDs are exact."""
from contextlib import nullcontext
from .death_mark_ii_assets import DeathMarkTextArchive
from .death_mark_linked_atlas import DeathMarkLinkedTextures, VARIANT as LINKED
from .snapshot import same
from scriptneko.sdk import ArchiveIndex, GameAssetError

ID='vn_unity_container:death-mark-ii-localized-database'
VARIANT='death-mark-ii-unity2022-en-ja-linked-v1'
PINS={'en':-744526044527639227,'ja':-7570904634181150380}


class JapaneseTextArchive(DeathMarkTextArchive):
    @staticmethod
    def accepts(member):
        return (member.state.class_id, member.state.path_id) in {
            (114,PINS['ja']), (49,6782843932260529245),
        }


class LocaleOwner(DeathMarkLinkedTextures):
    codec_id=ID

    def __init__(self,cancellation=None):
        super().__init__(cancellation)
        self.english=DeathMarkLinkedTextures(cancellation)
        self.japanese=JapaneseOwner(cancellation)

    def validate_config(self,config):
        if dict(config)!={'variant':VARIANT}:
            raise GameAssetError('config','Select the exact Death Mark II EN/JA database')

    def select(self,context):
        if context.source_locale not in PINS:
            raise GameAssetError('locale','Choose English or Japanese for the exact Death Mark II database')
        return self.english if context.source_locale=='en' else self.japanese

    def inspect(self,sources,config,*,context):
        self.validate_context(config,context=context)
        owner=self.select(context)
        idx=owner.inspect(sources,owner_config(),context=context)
        return ArchiveIndex(ID,idx.members,(context.source_locale,idx))

    def read_member(self,sources,index,key,output,config,*,context):
        self.read_members(sources,index,(key,),lambda _: nullcontext(output),config,context=context)

    def read_members(self,sources,index,keys,open_output,config,*,context):
        fresh=self.inspect(sources,config,context=context)
        if not same(fresh,index):
            raise GameAssetError('snapshot','Selected Death Mark II source locale or native files changed')
        self.select(context).read_members(sources,fresh.state[1],keys,open_output,owner_config(),context=context)

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        fresh=self.inspect(sources,config,context=context)
        if not same(fresh,index):
            raise GameAssetError('snapshot','Selected Death Mark II source locale or native files changed')
        self.select(context).rebuild(sources,fresh.state[1],replacements,outputs,owner_config(),context=context)


def owner_config():
    return {'variant':LINKED}


class JapaneseOwner(DeathMarkLinkedTextures):
    archive_class=JapaneseTextArchive
