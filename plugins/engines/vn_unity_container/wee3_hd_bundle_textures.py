# SPDX-License-Identifier: GPL-3.0-only
"""Extend the fixed native bundle scope with three explicitly tiled BC3 objects."""
from scriptneko.sdk import ArchiveIndex

from .wee3_hd_bundle_storage import (
    CONTEXT, Snapshot, Storage, Wee3UnityFS, deny,
)
from .wee3_hd_large_bc3_tiles import SIZE_SET
from .wee3_hd_bundle_large_projection import LargeStreams


ID='vn_unity_container:wee3-hd-unityfs-all-textures'
PATH_IDS={-71845270759822153,1869208502851135629,3956491091124998264}


class FullWee3UnityFS(Wee3UnityFS):
    codec_id=ID

    def __init__(self,cancellation=None):
        super().__init__(cancellation)
        self.tiles=LargeStreams(cancellation)

    def inspect(self,source,config):
        ordinary=super().inspect(source,config)
        group=ordinary.state.carrier
        if group!='others':
            return ArchiveIndex(ID,ordinary.members,ordinary.state)
        outer=Storage(group,self.cancellation)
        streams=outer.streams(source,ordinary.state.outer)
        cab,sidecar=streams
        native=self.tiles.inspect(streams,self.native_settings(cab,sidecar),context=CONTEXT)
        previous={member.key:member for member in ordinary.members}
        added=tuple(member for member in native.members if member.key not in previous)
        specs=native.state.asset_index
        if (len(native.members)!=21 or len(added)!=3
                or {specs.member(m.state.object_key).state.path_id for m in added}!=PATH_IDS
                or {(m.state.layout.width,m.state.layout.height) for m in added}!=SIZE_SET
                or any(m.state.pixel_file!=sidecar or m.state.tail for m in added)
                or any(native.member(key)!=member or native.member(key).state!=member.state for key,member in previous.items())):
            deny('variant','WEE3 large embedded BC3 texture set differs from the proven native roster')
        spans=sorted((m.state.pixel_offset,m.state.pixel_offset+m.state.layout.byte_count) for m in native.members)
        if any(a[1]>b[0] for a,b in zip(spans,spans[1:])):
            deny('variant','WEE3 private large texture extents overlap another native asset')
        return ArchiveIndex(ID,native.members,Snapshot(group,ordinary.state.outer,native))
