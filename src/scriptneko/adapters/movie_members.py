# SPDX-License-Identifier: GPL-3.0-only
"""Read only catalogued video windows. Never pass an archive handle to FFmpeg."""
from .movie_preview import MovieSlice

STORAGE = ('iga-video', 'unity-resource', 'unity-stripped-resource')


def storage_available(storage):
    # The optional codecs may have been uninstalled since the original import.
    try:
        if storage == 'iga-video':
            from plugins.vn_innocent_grey.iga import encoded_block
            return callable(encoded_block)
        if storage not in STORAGE:
            return False
        from plugins.vn_unity_container.bundle_textures import NodeStream, RangeReader
        from plugins.vn_unity_container.extended_bundle import PlainUnityFSArchiveCodec
        if storage == 'unity-stripped-resource':
            from plugins.vn_unity_container.love_money_textures import StrippedMovieBundle
            return callable(StrippedMovieBundle)
        return all(map(callable, (PlainUnityFSArchiveCodec, NodeStream, RangeReader)))
    except ImportError:
        return False


class _IgaVideo(MovieSlice):
    def read(self, n=-1):
        from plugins.vn_innocent_grey.iga import MASK, encoded_block
        start = self.pos
        return encoded_block(super().read(n), MASK, start)


class _ResourceVideo(MovieSlice):
    def read(self, n=-1):
        left = self.size - self.pos
        remaining = left if n < 0 else min(n, left)
        parts = []
        while remaining:
            piece = super().read(min(65536, remaining))
            if not piece:
                raise ValueError('Truncated Unity video')
            parts.append(piece)
            remaining -= len(piece)
        return b''.join(parts)


def movie_member(stream, source):
    size, offset = source['size'], source['offset']
    storage = source.get('storage')
    if storage is None:
        return MovieSlice(stream, offset, size)
    if storage == 'iga-video':
        return _IgaVideo(stream, offset, size)
    if storage not in STORAGE:
        raise ValueError('Unknown movie storage')
    from plugins.vn_unity_container.bundle_textures import NodeStream, RangeReader
    from plugins.vn_unity_container.extended_bundle import PlainUnityFSArchiveCodec, VARIANT
    if storage == 'unity-stripped-resource':
        from plugins.vn_unity_container.love_money_textures import StrippedMovieBundle
        codec = StrippedMovieBundle()
        variant = codec.variant
    else:
        codec = PlainUnityFSArchiveCodec()
        variant = VARIANT
    stream.seek(0)
    index = codec._inspect(stream, {'variant': variant}, private_node_limit=2**31)
    node, = [n for n in index.state.nodes if n.name.endswith(b'.resource')]
    if not 0 <= offset < offset + size <= node.size:
        raise ValueError('Movie outside resource')
    return _ResourceVideo(NodeStream(RangeReader(stream, codec, index), node), offset, size)
