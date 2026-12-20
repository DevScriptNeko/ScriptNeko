# SPDX-License-Identifier: GPL-3.0-only
"""Keep both duplicate ARC20 members while allowing distinct verified BGR24 writes."""
from collections.abc import Mapping
from struct import unpack_from

from .archive import _same_file,_size
from .wonderful import ImageArc
from .wonderful_padded_arc import SELECTED,PreservedCollisionArc,_NativeDirectoryOutput,padded,padded_alpha,require
from .wonderful_bgr24_stream import inspect


class Bgr24CollisionArc(PreservedCollisionArc):
    codec_id = 'vn_bgi:wonderful-bgr24-edit-collision-arc'

    def rebuild(self,source,index,replacements,output,config):
        require(isinstance(replacements,Mapping) and not _same_file(source,output),'Invalid CBG2 archive outputs')
        current = self._checked(source,index,config)
        for key,incoming in replacements.items():
            require(not _same_file(incoming,output) and not _same_file(incoming,source),
                    'The replacement source must be independent of the native archive')
            member = next((row for row in current.members if row.key==key),None)
            require(self.amendable(member),
                    'The admitted native directory does not permit editing the duplicate slots')
            original = self._read(source,member.state.offset,member.size)
            length = _size(incoming)
            require(180<=length<=32*1024**2,'Unexpected CBG2 replacement size')
            payload = self._read(incoming,0,length)
            if key==SELECTED:
                require(padded_alpha(padded(original))==padded_alpha(padded(payload)),
                        'CBG2 padding alpha changed')
            else:
                self.validate_color(member,original,payload)
        return ImageArc.rebuild(self,source,index,replacements,_NativeDirectoryOutput(output),config)


    def validate_color(self, member, original, payload):
        require(unpack_from('<I',original,20)[0]==24 and payload[:180]==original[:180],
                'CBG2 BGR24 edits must preserve original geometry and quantizers')
        inspect(payload)


    def amendable(self, member):
        return member is not None and member.state.ordinal not in (123,124)
