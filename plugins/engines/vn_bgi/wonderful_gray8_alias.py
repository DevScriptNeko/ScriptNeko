# SPDX-License-Identifier: GPL-3.0-only
"""Expose the identical Gray8 archive aliases as one atomic edit."""

from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO

from scriptneko.sdk import ArchiveIndex
from .archive import _same_file, _size
from .wonderful import ImageArc
from .wonderful_bgr24_stream import inspect, require
from .wonderful_gray8_arc import Gray8CollisionArc
from .wonderful_padded_arc import COUNT, DUPLICATE_SHA, MEMBER


FIRST, SECOND = 123,124
LIMIT = 32*1024**2


class _MirroredArc(Gray8CollisionArc):
    def inspect(self,source,config):
        index = ImageArc.inspect(self,source,config)
        require(len(index.members)==COUNT and index.members[79].name==MEMBER,
                'The ARC20 directory does not match the known mask layout')
        first,second = index.members[FIRST],index.members[SECOND]
        require(first.size==second.size and 180<=first.size<=LIMIT,'The mirrored Gray8 members differ in size')
        one = self._read(source,first.state.offset,first.size)
        two = self._read(source,second.state.offset,second.size)
        require(one==two,'Both physical copies of the Gray8 mask must remain identical')
        inspect(one,depth=8)
        return index

    def amendable(self,member):
        return member is not None

    def validate_color(self,member,original,payload):
        if member.state.ordinal not in (FIRST,SECOND):
            return super().validate_color(member,original,payload)
        require(sha256(original).hexdigest()==DUPLICATE_SHA and payload[:180]==original[:180],
                'A mirrored replacement requires the exact original Gray8 source')
        inspect(payload,depth=8)


class MirroredGray8Arc:
    api_version,version,can_write = 1,'1.0.0',True
    codec_id = 'vn_bgi:wonderful-gray8-mirrored-collision-arc'

    def __init__(self):
        self.native = _MirroredArc()

    def validate_config(self,config):
        self.native.validate_config(config)

    def inspect(self,source,config):
        full = self.native.inspect(source,config)
        return ArchiveIndex(self.codec_id,full.members[:SECOND]+full.members[SECOND+1:],full)

    def _index(self,source,index,config):
        require(type(index) is ArchiveIndex and index.codec_id==self.codec_id
                and type(index.state) is ArchiveIndex,'A mirrored ARC20 index is required')
        source_index = self.inspect(source,config)
        require(source_index.members==index.members,'ARC20 logical mask index changed')
        self.native._checked(source,index.state,config)
        require(source_index.state.members==index.state.members,'ARC20 physical mask index changed')
        return index.state

    def read_member(self,source,index,key,output,config):
        full = self._index(source,index,config)
        index.member(key)
        return self.native.read_member(source,full,key,output,config)

    def rebuild(self,source,index,replacements,output,config):
        require(isinstance(replacements,Mapping),'Invalid mirrored ARC20 replacements')
        full = self._index(source,index,config)
        primary,alias = full.members[FIRST],full.members[SECOND]
        require(alias.key not in replacements,'The secondary mask is edited through its primary entry')
        changes = dict(replacements)
        if primary.key in changes:
            stream = changes[primary.key]
            require(not _same_file(source,stream) and not _same_file(output,stream),
                    'Mirrored edits require a distinct replacement stream')
            length = _size(stream)
            require(180<=length<=LIMIT,'Unexpected mirrored Gray8 replacement size')
            content = self.native._read(stream,0,length)
            changes[primary.key] = BytesIO(content)
            changes[alias.key] = BytesIO(content)
        return self.native.rebuild(source,full,changes,output,config)
