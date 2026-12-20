# SPDX-License-Identifier: GPL-3.0-only
"""Exact Ch.4 v15 TextRefresher and texture package composition."""
from io import BytesIO
from tempfile import TemporaryFile

from plugins.vn_higurashi4_unity.native import SCFG, StockTextures
from plugins.vn_unity_container.archive import _aliases, _size, _write
from plugins.vn_unity_container.corpse_factory import packed
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit

from plugins.vn_higurashi_earlier_scene_labels.labels import Edition, fields, visible


OWNER='vn_higurashi4_scene_labels'
PACKAGE=OWNER+':labels-and-stock-textures'
LABEL=OWNER+':bilingual-label'
ASSET='HigurashiEp04_Data/sharedassets0.assets'
SIDECAR=ASSET+'.resS'
KEY='menu-label'
LABELS=(1187,1188,1189,1190,1209,1210,1215,1216,1221,1224,1225,1228,1233,1234,1351,1423,1428,1429,
        1434,1439,1444,1445,1446,1447)
EDITION=Edition('5.4.1f1','3f0c8675bcc6bce45695bded1a0d37369cc410399b561c285376ff57b0c2a744',
                13_145_896,(1,267),47_296,())


def require(value,message):
    if not value:
        raise GameAssetError('metadata',message)


class MenuLabel:
    api_version,version,format_id=1,'1.0.0',LABEL

    def validate_config(self,config):
        if dict(config) not in ({'language':'en'},{'language':'ja'}):
            raise FormatError('config','Choose one exact Ch.4 text column')

    def parse(self,raw,config):
        self.validate_config(config)
        terms=fields(raw,EDITION)
        slot=('en','ja').index(config['language'])
        return Document(LABEL,raw,(Unit(KEY,terms[slot],order=0),),terms)

    def render(self,document,translations,config):
        if self.parse(document.raw,config)!=document or set(translations)-{KEY}:
            raise FormatError('snapshot','Ch.4 bilingual source changed')
        if KEY not in translations:
            return document.raw
        value=translations[KEY]
        if not visible(value):
            raise FormatError('literal','Enter one bounded plain-text Ch.4 label')
        terms=list(document.state)
        terms[('en','ja').index(config['language'])]=value
        return document.raw[:32]+b''.join(map(packed,terms))


class Combined(StockTextures):
    codec_id=PACKAGE

    @staticmethod
    def validate_config(config):
        StockTextures.validate_config(config)
        require(config['asset_file']==ASSET and tuple(config['resource_files'])==(SIDECAR,),
                'Capture both exact Ch.4 menu and texture files')

    def chosen(self,index):
        selected={row.state.path_id:row for row in index.members if row.state.path_id in LABELS}
        require(tuple(sorted(selected))==LABELS and all(row.state.class_id==114 for row in selected.values()),
                'The native Ch.4 menu-label objects differ')
        return selected

    def read_label(self,sources,index,record):
        pos=index.state.data_offset+record.state.relative_offset
        raw=self.serialized.read(sources[ASSET],pos,record.size)
        fields(raw,EDITION)
        return raw

    def inspect(self,sources,config,*,context):
        index=super().inspect(sources,config,context=context)
        archive=index.state.asset_index
        labels=[]
        for number,record in self.chosen(archive).items():
            raw=self.read_label(sources,archive,record)
            labels.append(ArchiveMember(f'labels/{number:04d}',f'labels/{number:04d}.object',len(raw),
                                        archive.state.data_offset+record.state.relative_offset))
        return ArchiveIndex(self.codec_id,(*index.members,*labels),index.state)

    def project(self,sources,member,output):
        if member.key.startswith('labels/'):
            data=self.serialized.read(sources[ASSET],member.state,member.size)
            fields(data,EDITION)
            _write(output,data)
            return
        super().project(sources,member,output)

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        labels={key:value for key,value in replacements.items() if key.startswith('labels/')}
        if not labels:
            super().rebuild(sources,index,replacements,outputs,config,context=context)
            return
        fresh=self.checked(sources,index,config,context)
        require(set(sources)==set(outputs),'Ch.4 needs complete native package outputs')
        require(all(not _aliases(source,output) for source in sources.values() for output in outputs.values())
                and not _aliases(outputs[ASSET],outputs[SIDECAR])
                and all(_size(output)==0 for output in outputs.values()),'Ch.4 outputs must be independent and empty')
        admitted={}
        for key,value in labels.items():
            member=fresh.member(key)
            require(not any(_aliases(value,row) for row in (*sources.values(),*outputs.values()))
                    and 48<=_size(value)<=2048,'Ch.4 replacement is outside its bounded input contract')
            revised=self.serialized.read(value,0,_size(value))
            original=self.serialized.read(sources[ASSET],member.state,member.size)
            baseline,changed=fields(original,EDITION),fields(revised,EDITION)
            require(original[:32]==revised[:32] and sum(a!=b for a,b in zip(baseline,changed,strict=True))<=1,
                    'Ch.4 label must preserve its native binding and other language')
            if original!=revised:
                admitted[int(key.split('/')[-1])]=BytesIO(revised)
        image_changes={key:value for key,value in replacements.items() if key not in labels}
        with TemporaryFile() as intermediate:
            super().rebuild(sources,index,image_changes,{**outputs,ASSET:intermediate},config,context=context)
            revised=self.serialized.inspect(intermediate,SCFG)
            new_records=self.chosen(revised)
            self.serialized.rebuild(intermediate,revised,{new_records[n].key:body for n,body in admitted.items()},
                                    outputs[ASSET],SCFG)
