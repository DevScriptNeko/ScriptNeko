"""Original explicit UnityFS6/7/8+LZMA gate. SPDX-License-Identifier: GPL-3.0-only

Facts reviewed at fixed AssetStudio/UnityPy sources: five LZMA property bytes,
raw compressed stream, externally supplied expanded size; format>=7 alignment.
Only Python's bounded public LZMA API is used, never either source decoder.
"""
import lzma
import struct

from scriptneko.sdk import GameAssetError
from .archive import UnityFSArchiveCodec, MAX_BLOCK

VARIANT = "unityfs-6-7-8-raw-lz4-lzma-v1"


class PlainUnityFSArchiveCodec(UnityFSArchiveCodec):
    codec_id = "vn_unity_container:unityfs-plain"
    version = "1.0.0"
    variant = VARIANT
    formats = (6, 7, 8)
    methods = (0, 1, 2, 3)

    @staticmethod
    def _block_limit(method):
        return 32 * 1024**2 if method == 1 else MAX_BLOCK

    def _decode(self, raw, expected, method, limit):
        if method != 1:
            return super()._decode(raw, expected, method, limit)
        self._check()
        if (type(raw) is not bytes or len(raw) < 6 or not 1 <= expected <= limit
                or raw[0] >= 225 or not 4096 <= struct.unpack_from("<I", raw, 1)[0] <= 64 * 1024**2):
            raise GameAssetError("compression", "Unity LZMA properties exceed the explicit dictionary/output budget")
        # FORMAT_ALONE adds only the standard known-size envelope around the
        # native five-byte properties/raw LZMA stream; no transform is guessed.
        framed = raw[:5] + struct.pack("<Q", expected) + raw[5:]
        try:
            decoder = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE, memlimit=96 * 1024**2)
            result = decoder.decompress(framed, max_length=expected + 1)
        except lzma.LZMAError as error:
            raise GameAssetError("compression", "Invalid or over-budget ordinary Unity LZMA stream") from error
        if len(result) != expected or not decoder.eof or decoder.unused_data:
            raise GameAssetError("compression", "Unity LZMA output/trailing boundary differs from declared size")
        self._check()
        return result

    @staticmethod
    def _encode_metadata(raw, method):
        if method != 1:
            return UnityFSArchiveCodec._encode_metadata(raw, method)
        # Native Unity metadata stores the five-byte properties then raw LZMA;
        # its expanded length already belongs to the UnityFS header.
        framed = lzma.compress(bytes(raw), format=lzma.FORMAT_ALONE, preset=3)
        return framed[:5] + framed[13:]


class LargeSpriteBundle(PlainUnityFSArchiveCodec):
    """Single LZMA block with one CAB and its resS, plus raw append-only edits."""
    codec_id = "vn_unity_container:unityfs-sprite96"
    variant = "unityfs8-sprite-single-lzma96-v1"
    formats = (8,)

    def _ratio_allowed(self, source, physical, stored, plain, flags):
        if super()._ratio_allowed(source, physical, stored, plain, flags):
            return True
        # A single stock AOISHIRO plane has mostly empty pixels. Its LZMA
        # block survives unchanged when a replacement is appended.
        from hashlib import sha256
        if (stored, plain, flags) != (28266, 32616444, 65):
            return False
        digest = sha256(self._read(source, physical, stored)).hexdigest()
        return digest == 'a7eb1e15cf9812c2c931f03d0379a02e31b1ba409b95aca989dd72bc5ed59627'

    @staticmethod
    def _block_limit(method):
        return 96 * 1024**2 if method == 1 else MAX_BLOCK

    def inspect(self, source, config):
        index = super().inspect(source, config)
        s = index.state
        if (len(s.members) != 2 or not s.blocks or s.blocks[0].flags != 65
                or s.flags != 579 or s.expanded > 192 * 1024**2
                or any(b.flags for b in s.blocks[1:]) or any(s.metadata[:16])
                or s.members[0].state.offset or s.members[0].size > 65536
                or s.members[1].size > 96 * 1024**2
                or s.members[1].name != s.members[0].name + ".resS"):
            raise GameAssetError("variant", "Expected one LZMA sprite CAB and companion stream")
        return index
