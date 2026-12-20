# SPDX-License-Identifier: GPL-3.0-only
"""One physical owner for the localized text and two database textures."""
from contextlib import nullcontext
from dataclasses import dataclass
import tempfile

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .archive import _size, _aliases, _write
from .death_mark_ii_assets import DeathMarkSpeechPackage, DeathMarkTextureArchive
from .freeze import mapping
from .snapshot import same

ID = 'vn_unity_container:death-mark-ii-linked-textures'
VARIANT = 'death-mark-ii-unity2022-linked-textures-v2'


@dataclass(frozen=True)
class Proof:
    speech: ArchiveIndex
    pictures: ArchiveIndex


class DeathMarkLinkedTextures(DeathMarkSpeechPackage):
    codec_id = ID
    batch_read_api_version = 1

    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        self.pictures = DeathMarkTextureArchive(cancellation)
        self.texture_config = {'variant': self.pictures.variant}

    def validate_config(self, config):
        if dict(config) != {'variant': VARIANT}:
            raise GameAssetError('config', 'Select the joint Death Mark II database variant')

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        streams = self.streams(sources)
        speech = self._inspect(streams)
        pictures = self.pictures.inspect(streams[self.story], self.texture_config)
        if len(pictures.members) != 2:
            raise GameAssetError('variant', 'Expected exactly two native database textures')
        return ArchiveIndex(ID, (*speech.members,
            *(ArchiveMember(m.key,m.name,m.size) for m in pictures.members)), Proof(speech,pictures))

    def checked_full(self, streams, index, config, context):
        native = self.inspect(streams,config,context=context)
        if type(index) is not ArchiveIndex or not same(index,native):
            raise GameAssetError('snapshot', 'Native database package changed')
        return native

    def read_member(self, sources, index, key, output, config, *, context):
        self.read_members(sources,index,(key,),lambda _: nullcontext(output),config,context=context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        streams=self.streams(sources)
        current=self.checked_full(streams,index,config,context)
        if (type(keys) is not tuple or len(keys)>3 or any(type(k) is not str for k in keys)
                or len(keys) != len(set(keys)) or not callable(open_output)):
            raise GameAssetError('key','Expected at most three distinct database members')
        for key in keys:
            member=current.member(key)
            with open_output(key) as out:
                if _size(out) or any(_aliases(out,s) for s in streams.values()):
                    raise GameAssetError('stream','Database member output must be empty and independent')
                if member.key=='speech':
                    super().read_member(streams,current.state.speech,key,out,config,context=context)
                else:
                    self.pictures.read_member(streams[self.story],current.state.pictures,key,out,self.texture_config)
        self.checked_full(streams,index,config,context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        streams, sinks = self.streams(sources), self.streams(outputs)
        current=self.checked_full(streams,index,config,context)
        changes=dict(mapping(replacements,3))
        for key in changes:
            current.member(key)
        if any(_size(sink) or any(_aliases(sink,s) for s in streams.values()) for sink in sinks.values()):
            raise GameAssetError('stream','Database outputs must be empty and independent')
        if any(any(_aliases(v,s) for s in (*streams.values(),*sinks.values())) for v in changes.values()):
            raise GameAssetError('stream','Database replacements must be independent of source and output')
        voice=changes.pop('speech',None)
        original=current.state.speech
        with (tempfile.TemporaryFile(mode='w+b') as draft,
                tempfile.TemporaryFile(mode='w+b') as story_out,
                tempfile.TemporaryFile(mode='w+b') as scenario_out):
            # First update the two picture payloads under their native texture
            # constraints. Then re-select the text object from the exact draft.
            self.pictures.rebuild(streams[self.story],current.state.pictures,changes,draft,self.texture_config)
            if voice is None:
                self.archive.rebuild(streams[self.scenario],original.state.scenario,{},scenario_out,self.archive_config)
                story_out=draft
            else:
                prepared={self.story:draft,self.scenario:streams[self.scenario]}
                reindexed=self._inspect(prepared)
                pending={self.story:story_out,self.scenario:scenario_out}
                super().rebuild(prepared,reindexed,{'speech':voice},pending,config,context=context)
            verified={self.story:story_out,self.scenario:scenario_out}
            after=self.inspect(verified,config,context=context)
            if [(m.key,m.name) for m in current.members]!=[(m.key,m.name) for m in after.members]:
                raise GameAssetError('snapshot','Rebuilt database member identities changed')
            self.checked_full(streams,index,config,context)
            for name, verified_stream in verified.items():
                verified_stream.seek(0)
                for block in iter(lambda:verified_stream.read(65536),b''):
                    _write(sinks[name],block)
