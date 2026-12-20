# SPDX-License-Identifier: GPL-3.0-only
"""Additive confirmed chapter title member to the original LOOPERS story package."""
from collections.abc import Mapping
from io import BytesIO
from struct import unpack_from

from scriptneko.sdk import ArchiveIndex,ArchiveMember,FormatError,GameAssetError

from .archive import _aliases,_empty_output,_fail,_length,_write
from .cz import CzImageCodec
from .loopers_dialogue import U32,project,records,unpack
from .loopers_pak import TEXT_CONFIG
from .loopers_story import FILES,PARAM,SCRIPT,LoopersStory,relocate_bookmarks
from .loopers_story import VARIANT as LEGACY
from .loopers_titles_dialogue import CONFIG as FORMAT, LoopersEnglishTitlesDialogue
from .script import MAX_BYTES
from .loopers_dialogue import MAX_VOICE_BYTES

ID="vn_luca:loopers-english-titles-story"
CONFIG={"variant":"loopers-english-chapter-titles-story-v1"}
TITLE="_varstr"


class LoopersEnglishTitlesStory(LoopersStory):
    codec_id=ID

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            _fail("config","Select the exact chapter-title LOOPERS story package")

    def baseline_context(self,context):
        return context

    def document_codec(self):
        return LoopersEnglishTitlesDialogue(),FORMAT

    def snapshot(self,sources,config,context):
        self.validate_context(config,context=context)
        base=LoopersStory()
        old,archive,scenes,metadata,marker,labels=base.snapshot(sources,{"variant":LEGACY},self.baseline_context(context))
        title=next((m for m in archive.members if m.name==TITLE),None)
        if title is None or title.state.native_id!=23 or not 1 <= title.size <= 256*1024:
            _fail("variant","LOOPERS chapter title member has unqualified layout")
        codec,codec_config=self.document_codec()
        raw=self._read(sources[SCRIPT],title)
        try:
            titles=codec.parse(project(raw,metadata),codec_config)
            if len(titles.units)!=17:
                _fail("variant","LOOPERS does not have all original English chapter titles")
            for m in scenes.values():
                raw=self._read(sources[SCRIPT],m)
                chapter=m.state.native_id
                references=[raw[r.params:r.stop] for r in records(raw) if r.opcode==11]
                expected=(201+3*(chapter-1),202+3*(chapter-1),203+3*(chapter-1))
                if (len(references)!=1 or len(references[0])!=10
                        or unpack_from("<I3H",references[0])!=(1,*expected)):
                    _fail("variant","LOOPERS chapter title reference changed")
        except FormatError as error:
            raise GameAssetError("variant","LOOPERS chapter title table cannot be verified") from error
        scenes=dict(scenes,**{title.key:title})
        members=old.members+(ArchiveMember(title.key,title.name,len(project(b"",metadata))+title.size),)
        return ArchiveIndex(self.codec_id,members,old.state),archive,scenes,metadata,marker,labels

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        archive,scenes,meta,marker,before=self.checked(sources,index,config,context)
        if not isinstance(replacements,Mapping) or set(replacements)-scenes.keys() or not isinstance(outputs,Mapping) or set(outputs)!=FILES:
            _fail("sources","LOOPERS export requires known exact chapter members and both native outputs")
        streams=[*sources.values(),*outputs.values(),*replacements.values()]
        if any(_aliases(a,b) for i,a in enumerate(streams) for b in streams[i+1:]):
            _fail("stream","LOOPERS native inputs and outputs must be independent")
        labels=list(before)
        codec,codec_config=self.document_codec()
        edits={}
        for key,stream in replacements.items():
            size=_length(stream)
            if not 1<=size<=MAX_BYTES+MAX_VOICE_BYTES:
                _fail("bounds","LOOPERS replacement exceeds its native byte budget")
            member=scenes[key]
            native=self._read(sources[SCRIPT],member)
            raw=self.archive._read(stream,0,size)
            try:
                old=codec.parse(project(native,meta),codec_config)
                new=codec.parse(raw,codec_config)
                changes={a.key:b.source for a,b in zip(old.units,new.units,strict=True) if a.source!=b.source}
                if codec.render(old,changes,codec_config)!=raw:
                    _fail("variant","LOOPERS native replacement changed bytes outside selected fields")
                _,checked,_=unpack(raw)
                if member.name!=TITLE:
                    shifts={a.offset:b.offset for a,b in zip(old.state[0],new.state[0],strict=True)}
                    ordinal=member.state.native_id
                    labels[ordinal]=relocate_bookmarks(labels[ordinal],shifts)
            except (FormatError,ValueError) as error:
                raise GameAssetError("variant","LOOPERS native replacement failed original-based validation") from error
            if checked!=native:
                edits[key]=BytesIO(checked)
        if labels!=before:
            raw=b"\r\n".join(labels)
            edits[marker.key]=BytesIO(b"LZW\0"+U32.pack(len(raw))+CzImageCodec()._pack(raw))
        _empty_output(sources[PARAM],outputs[PARAM])
        for chunk in self.archive._blocks(sources[PARAM],0,_length(sources[PARAM])):
            _write(outputs[PARAM],chunk)
        self.archive.rebuild(sources[SCRIPT],archive,edits,outputs[SCRIPT],TEXT_CONFIG)



def editor_index(identity, original):
    """Project explicit editor filenames while preserving native keys and bindings."""
    members = tuple(ArchiveMember(member.key, member.name + ".snt", member.size)
                    for member in original.members)
    return ArchiveIndex(identity, members, original.state)


class LoopersPublishedTitlesStory(LoopersEnglishTitlesStory):
    """Give extensionless native project documents an explicit editor suffix."""
    codec_id = "vn_luca:loopers-english-editor-story"
    variant = "loopers-english-editor-story-v1"

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {"variant": self.variant}:
            _fail("config", "Select the LOOPERS editor story projection")

    def snapshot(self, sources, config, context):
        self.validate_context(config, context=context)
        raw, archive, scenes, metadata, marker, labels = LoopersEnglishTitlesStory().snapshot(
            sources, CONFIG, context)
        return editor_index(self.codec_id, raw), archive, scenes, metadata, marker, labels
