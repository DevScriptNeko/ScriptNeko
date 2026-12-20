# SPDX-License-Identifier: GPL-3.0-only
"""Add the proven ChapterJumpButton locale slots to the Hou+ 40-label package."""

from struct import unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, Unit

from .coffee2_stream_package import TextRecord, fail
from .corpse_factory import packed, string
from .freeze import configuration, mapping
from .hou_scene_labels import (
    ASSET, KEY, LIMIT, SCRIPT_ID, HouPlusLabelTexturePackage, legitimate, locale_index, parse_label,
)


FORMAT = 'vn_unity_container:hou-plus-ui-and-chapter-label'
SCHEMA = 'hou-plus-2019-text-refresher-and-chapter-jump-v1'
CHAPTERS = {1640:0,1796:1,1797:5,1798:7,1799:10,1800:4,1801:3,1803:9,1804:8,1805:6,1806:2}
MEMBERS = {f'class-114/path-p{key}.object': number for key,number in CHAPTERS.items()}


def fields(raw):
    if type(raw) is not bytes or not 48<=len(raw)<=LIMIT:
        raise FormatError('variant','Expected a bounded native Hou+ menu object')
    reference=unpack_from('<q',raw,20)[0]
    if reference==SCRIPT_ID:
        return parse_label(raw),raw[:32],b''
    if (reference!=151 or len(raw)<100 or unpack_from('<iqI',raw,16)!=(1,151,0)
            or unpack_from('<I',raw,12)[0] not in (0,1)):
        raise FormatError('variant','Expected the exact Hou+ ChapterJumpButton layout')
    en,next_offset=string(raw,68,768)
    ja,end=string(raw,next_offset,768)
    suffix=raw[end:]
    if (len(suffix)!=4 or unpack_from('<i',suffix)[0] not in range(11)
            or not legitimate(en) or not legitimate(ja) or raw!=raw[:68]+packed(en)+packed(ja)+suffix):
        raise FormatError('literal','A chapter label must retain its native shape and navigation target')
    return (en,ja),raw[:68],suffix


class HouPlusMenuText:
    api_version,version,format_id=1,'1.0.0',FORMAT

    @staticmethod
    def validate_config(config):
        try:
            value=configuration(config)
        except ValueError as error:
            raise FormatError('config','Invalid Hou+ menu configuration') from error
        if set(value)!={'variant','language'} or value['variant']!=SCHEMA:
            raise FormatError('config','Select the qualified Hou+ menu or chapter label')
        locale_index(value['language'])

    def parse(self,raw,config):
        self.validate_config(config)
        values,start,suffix=fields(raw)
        index=locale_index(config['language'])
        return Document(FORMAT,raw,(Unit(KEY,values[index],order=0),),(values,start,suffix))

    def render(self,document,translations,config):
        if self.parse(document.raw,config)!=document:
            raise FormatError('snapshot','The native menu title differs from its source snapshot')
        if any(key!=KEY for key in translations):
            raise FormatError('keys','Select the original menu label key')
        if KEY not in translations:
            return document.raw
        if not legitimate(translations[KEY]):
            raise FormatError('literal','An edited Hou+ title must remain a bounded plain string')
        values,start,suffix=document.state
        edited=list(values)
        edited[locale_index(config['language'])]=translations[KEY]
        return start+b''.join(map(packed,edited))+suffix


class HouPlusExtendedMenuPackage(HouPlusLabelTexturePackage):
    codec_id='vn_unity_container:hou-plus-menu-and-chapter-with-textures'

    def inspect(self,sources,config,*,context):
        try:
            sources,config=mapping(sources,2),configuration(config)
        except ValueError:
            fail('config','Invalid Hou+ chapter label package')
        index=super().inspect(sources,config,context=context)
        assets=index.state.asset_index
        extra=[]
        for member in assets.members:
            if member.name not in MEMBERS:
                continue
            offset=assets.state.data_offset+member.state.relative_offset
            if member.state.class_id!=114 or not 100<=member.size<=LIMIT:
                fail('variant','An expected Hou+ chapter item differs from its native type or size')
            try:
                _,_,suffix=fields(self.serialized.read(sources[ASSET],offset,member.size))
            except FormatError:
                fail('variant','An expected Hou+ chapter item differs from its native shape')
            if len(suffix)!=4 or unpack_from('<i',suffix)[0]!=MEMBERS[member.name]:
                fail('variant','An expected Hou+ chapter has a different native navigation target')
            extra.append(ArchiveMember(member.key,member.name,member.size,TextRecord(ASSET,offset,b'',b'')))
        if len(extra)!=len(MEMBERS):
            fail('sources','A declared Hou+ chapter item is missing')
        return ArchiveIndex(self.codec_id,index.members+tuple(extra),index.state)

    @staticmethod
    def check_label_replacement(old,new,selected):
        try:
            before,source,suffix=fields(old)
            after,target,updated=fields(new)
        except FormatError:
            fail('metadata','The replacement Hou+ chapter item has an invalid shape')
        if source!=target or suffix!=updated or (selected is not None and before[1-selected]!=after[1-selected]):
            fail('metadata','A Hou+ label cannot change its other language, binding or navigation target')
