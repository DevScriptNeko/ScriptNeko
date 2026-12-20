"""Own MPK2 raw/zlib transport, isolated from the unchanged raw-only codec.

Reviewed path: impacto 914fae7c mpkarchive -> zlibstream uses ordinary zlib.
No upstream implementation copied. See README source gate and RFC1950/1951.
"""
from collections.abc import Mapping
from hashlib import sha256
import struct
import zlib

from .archive import (MpkArchiveCodec, CHUNK, MAX_ARCHIVE, MAX_MEMBER, HEADER_SIZE, ENTRY_SIZE,
                      _align, _copy, _emit, _fail, _read, _size, _write)

ZLIB_VARIANT = 'mpk-2.0-zlib-aligned2048-v1'
MAX_RATIO = 1000


def _aliases(first, second):
    if first is second:
        return True
    try:
        return first.fileno() == second.fileno()
    except (AttributeError, OSError, TypeError, ValueError):
        return False


class MpkZlibArchiveCodec(MpkArchiveCodec):
    codec_id = 'vn_mages_container:mpk-zlib'

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or dict(config) != {'variant': ZLIB_VARIANT}):
            _fail('config', 'Select the explicit standard-zlib MPK 2.0 aligned-2048 variant')

    def _compression_allowed(self, flag):
        return flag in (0, 1)

    def _valid_lengths(self, flag, stored, original):
        if flag == 0:
            return original == stored
        return 8 <= stored <= MAX_MEMBER and original <= stored * MAX_RATIO

    @staticmethod
    def _output(source, output):
        if _aliases(source, output):
            _fail('stream', 'MPK-zlib source and output must be independent')
        MpkArchiveCodec._output(source, output)

    def _plain_blocks(self, source, entry):
        source.seek(entry.offset)
        if entry.compression == 0:
            remaining = entry.size
            while remaining:
                block = _read(source, min(CHUNK, remaining), self.cancellation)
                remaining -= len(block)
                yield block
            return
        decoder = zlib.decompressobj(wbits=zlib.MAX_WBITS)
        remaining, produced = entry.stored, 0
        try:
            while remaining:
                pending = _read(source, min(CHUNK, remaining), self.cancellation)
                remaining -= len(pending)
                while True:
                    self.cancellation.check()
                    offered = len(pending)
                    # max_length=0 would be unbounded. One extra byte detects
                    # streams exceeding the declared size before that byte is emitted.
                    limit = min(CHUNK, entry.size - produced + 1)
                    block = decoder.decompress(pending, max_length=limit)
                    tail = decoder.unconsumed_tail
                    produced += len(block)
                    if produced > entry.size:
                        _fail('compression_length', 'MPK zlib data exceeds its declared output length')
                    if decoder.eof and (decoder.unused_data or tail or remaining):
                        _fail('compression_trailing', 'MPK requires exactly one zlib stream without trailing bytes')
                    if block:
                        yield block
                    if decoder.eof:
                        break
                    if tail:
                        if not block and len(tail) == offered:
                            _fail('compression', 'MPK zlib decompression made no progress')
                        pending = tail
                    elif len(block) == limit:
                        pending = b''  # Drain any buffered match with the same bounded limit.
                    else:
                        break
            if not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
                _fail('compression', 'MPK zlib stream is truncated or has unsupported framing')
            if produced != entry.size:
                _fail('compression_length', 'MPK zlib output length differs from its directory record')
        except zlib.error:
            _fail('compression', 'MPK standard zlib header, DEFLATE data or Adler-32 checksum is invalid')

    def read_member(self, source, index, member_key, output, config):
        snapshot = self._snapshot(source, index, config, key=member_key)
        self._output(source, output)
        for block in self._plain_blocks(source, snapshot.by_key[member_key]):
            _write(output, block, self.cancellation)
        self._snapshot(source, index, config, key=member_key)

    def _encoded_blocks(self, stream, length, compression, level, digest):
        encoder = zlib.compressobj(level=level, wbits=zlib.MAX_WBITS) if compression else None
        stream.seek(0)
        remaining = length
        while remaining:
            block = _read(stream, min(CHUNK, remaining), self.cancellation)
            digest.update(block)
            remaining -= len(block)
            encoded = encoder.compress(block) if encoder else block
            for start in range(0, len(encoded), CHUNK):
                self.cancellation.check()
                yield encoded[start:start + CHUNK]
        if stream.read(1) != b'' or _size(stream) != length:
            _fail('conflict', 'MPK-zlib replacement length changed during processing')
        if encoder:
            encoded = encoder.flush(zlib.Z_FINISH)
            for start in range(0, len(encoded), CHUNK):
                self.cancellation.check()
                yield encoded[start:start + CHUNK]

    def _measure(self, stream, length, compression, level):
        digest, stored = sha256(), 0
        for block in self._encoded_blocks(stream, length, compression, level, digest):
            stored += len(block)
            if stored > MAX_MEMBER:
                _fail('limit', 'MPK-zlib encoded replacement exceeds the member budget')
        return stored, digest.digest()

    def rebuild(self, source, index, replacements, output, config):
        snapshot = self._snapshot(source, index, config)
        self._output(source, output)
        if not isinstance(replacements, Mapping) or any(type(key) is not str or key not in snapshot.by_key for key in replacements):
            _fail('unknown_member', 'MPK-zlib replacements must name existing stable member keys')
        directory, changes, cursor = bytearray(snapshot.directory), [], snapshot.size
        for entry in snapshot.entries:
            self.cancellation.check()
            if entry.key not in replacements:
                continue
            replacement = replacements[entry.key]
            if _aliases(source, replacement) or _aliases(output, replacement):
                _fail('stream', 'MPK-zlib replacements must be independent streams')
            length = _size(replacement)
            if length > MAX_MEMBER:
                _fail('limit', 'MPK-zlib replacement exceeds the member budget')
            level = 6
            stored, digest = self._measure(replacement, length, entry.compression, level)
            if length == entry.size:
                original = sha256()
                for block in self._plain_blocks(source, entry):
                    original.update(block)
                if original.digest() == digest:
                    continue  # Keep even a differently compressed original stream byte exact.
            if entry.compression and length > stored * MAX_RATIO:
                # A very compressible legitimate edit must still satisfy the
                # explicit reader ratio budget. Standard stored DEFLATE blocks
                # retain zlib framing/Adler-32 without raising that budget.
                level = 0
                stored, repeated = self._measure(replacement, length, entry.compression, level)
                if repeated != digest:
                    _fail('conflict', 'MPK-zlib replacement changed during planning')
            offset = _align(cursor)
            if offset > MAX_ARCHIVE or stored > MAX_ARCHIVE - offset:
                _fail('limit', 'Rebuilt MPK-zlib exceeds the archive budget')
            struct.pack_into('<QQQ', directory, entry.slot * ENTRY_SIZE + 8, offset, stored, length)
            changes.append((entry, replacement, length, stored, offset, level, digest))
            cursor = offset + stored
        # Every compressed size and source digest is planned by a first bounded
        # pass. The second pass writes directly, without buffering a whole member.
        _emit(output, snapshot.header, self.cancellation)
        _emit(output, directory, self.cancellation)
        source.seek(HEADER_SIZE + len(snapshot.directory))
        _copy(source, output, snapshot.size - HEADER_SIZE - len(snapshot.directory), self.cancellation)
        position = snapshot.size
        for entry, replacement, length, stored, offset, level, expected in changes:
            if offset > position:
                _write(output, bytes(offset - position), self.cancellation)
            digest, written = sha256(), 0
            for block in self._encoded_blocks(replacement, length, entry.compression, level, digest):
                if len(block) > stored - written:
                    _fail('conflict', 'MPK-zlib replacement changed its encoded length')
                _write(output, block, self.cancellation)
                written += len(block)
            if written != stored or digest.digest() != expected:
                _fail('conflict', 'MPK-zlib replacement changed after planning')
            position = offset + stored
        self._snapshot(source, index, config)
