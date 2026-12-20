"""Own plain NSA/NBZ codec: uint32 BE length plus one standard bzip2 stream.

SPDX-License-Identifier: GPL-3.0-only
Original MIT notice retained in LICENSE; batch guards are GPL additions.

Format facts: WH Ponscripter 1d50e84c BaseReader.h, SarReader.cpp and
DirectReader.cpp (Ogapee GPL-2.0-or-later). No implementation copied/adapted.
Only host-supplied Python bz2 is used. Key tables and implicit codecs excluded.
"""
import bz2
from collections.abc import Mapping
from hashlib import sha256
import struct

from .archive import NSAArchiveCodec, CHUNK, MAX_ARCHIVE, MAX_MEMBER, _aliases, _fail, _size, _write

NBZ_VARIANT = 'plain-nsa-nbz-bzip2-v1'
# Bzip2's run-length stage can represent ordinary solid byte sequences at
# much higher ratios than DEFLATE. Keep a distinct finite budget plus the
# independent 256 MiB output ceiling and positive bounded decoder writes.
MAX_RATIO = 32768


class NSANBZArchiveCodec(NSAArchiveCodec):
    codec_id = 'vn_ponscripter:nsa-nbz'

    def _batch_require(self,member):
        self._require_supported(member)

    def _batch_blocks(self,source,record):
        yield from self._plain_blocks(source,record)

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': NBZ_VARIANT}:
            _fail('config', 'NSA-NBZ requires the explicit plain-nsa-nbz-bzip2-v1 variant')

    @staticmethod
    def _nbz_lengths(record):
        if record.stored < 18 or record.original > (record.stored - 4) * MAX_RATIO:
            _fail('compression_limit', 'NBZ stored length or expansion ratio is outside the explicit budget')

    def inspect(self, source, config):
        # The inherited snapshot check deliberately calls self.inspect again,
        # preserving these NBZ constraints when a source index is admitted.
        index = super().inspect(source, config)
        for member in index.members:
            self._check()
            if member.state.method == 4:
                self._nbz_lengths(member.state)
        return index

    @staticmethod
    def _require_supported(member):
        if not member.state.raw_supported and member.state.method != 4:
            _fail('unsupported', 'Only explicit method4 NBZ and plain method0 members are editable')

    def _plain_blocks(self, source, record):
        if record.method != 4:
            yield from self._blocks(source, record.offset, record.stored)
            return
        self._nbz_lengths(record)
        expected = struct.unpack('>I', self._read(source, record.offset, 4))[0]
        if expected != record.original:
            _fail('compression_length', 'NBZ prefix must match the pinned NSA original length')
        decoder, produced, remaining = bz2.BZ2Decompressor(), 0, record.stored - 4
        try:
            for encoded in self._blocks(source, record.offset + 4, record.stored - 4):
                remaining -= len(encoded)
                pending = encoded
                while True:
                    self._check()
                    block = decoder.decompress(pending, max_length=min(CHUNK, expected - produced + 1))
                    produced += len(block)
                    if produced > expected:
                        _fail('compression_length', 'NBZ bzip2 data exceeds the declared output length')
                    if decoder.eof and (decoder.unused_data or remaining):
                        _fail('compression_trailing', 'NBZ requires one bzip2 stream without trailing bytes')
                    if block:
                        yield block
                    if decoder.eof or decoder.needs_input:
                        break
                    if not block:
                        _fail('compression', 'NBZ bzip2 decompression made no progress')
                    pending = b''  # Drain buffered output under the same positive bound.
            if not decoder.eof:
                _fail('compression', 'NBZ bzip2 stream is truncated')
            if decoder.unused_data or produced != expected:
                _fail('compression_length', 'NBZ bzip2 stream does not match its exact declared length')
        except (OSError, EOFError):
            _fail('compression', 'NBZ bzip2 framing, block data or CRC is invalid')

    def read_member(self, source, index, member_key, output, config):
        self._checked(source, index, config)
        member = index.member(member_key)
        self._require_supported(member)
        if _aliases(source, output):
            _fail('stream', 'NSA-NBZ source and output must be independent')
        self._output(output)
        for block in self._plain_blocks(source, member.state):
            self._check()
            _write(output, block)
        self._checked(source, index, config)

    def _encoded_blocks(self, stream, length, method, digest):
        compressor = bz2.BZ2Compressor(9) if method == 4 else None
        if compressor:
            yield struct.pack('>I', length)
        for block in self._blocks(stream, 0, length):
            digest.update(block)
            encoded = compressor.compress(block) if compressor else block
            for start in range(0, len(encoded), CHUNK):
                self._check()
                yield encoded[start:start + CHUNK]
        if _size(stream) != length:
            _fail('conflict', 'NSA-NBZ replacement length changed during processing')
        if compressor:
            self._check()
            encoded = compressor.flush()
            for start in range(0, len(encoded), CHUNK):
                self._check()
                yield encoded[start:start + CHUNK]

    def _measure(self, stream, length, method):
        digest, stored = sha256(), 0
        for block in self._encoded_blocks(stream, length, method, digest):
            stored += len(block)
            if stored > MAX_MEMBER:
                _fail('limit', 'NSA-NBZ encoded replacement exceeds 256 MiB')
        return stored, digest.digest()

    def rebuild(self, source, index, replacements, output, config):
        state = self._checked(source, index, config)
        if not isinstance(replacements, Mapping) or _aliases(source, output):
            _fail('stream', 'NSA-NBZ needs a replacement mapping and independent output')
        changes, metadata, ending = {}, bytearray(state.metadata), state.size
        for key, stream in replacements.items():
            member = index.member(key)
            self._require_supported(member)
            if _aliases(source, stream) or _aliases(output, stream):
                _fail('stream', 'NSA-NBZ replacements must be independent streams')
            length = _size(stream)
            if length > MAX_MEMBER:
                _fail('limit', 'NSA-NBZ replacement exceeds 256 MiB')
            stored, digest = self._measure(stream, length, member.state.method)
            if length == member.size:
                original = sha256()
                for block in self._plain_blocks(source, member.state):
                    original.update(block)
                if original.digest() == digest:
                    continue
            if member.state.method == 4 and length > (stored - 4) * MAX_RATIO:
                _fail('compression_limit', 'NBZ replacement exceeds the explicit expansion ratio budget')
            changes[key] = (stream, length, stored, digest)
        # Plan in archive order, independent of mapping order. Method/name bytes
        # stay untouched, including every opaque unsupported record.
        for member in index.members:
            if member.key in changes:
                _, length, stored, _ = changes[member.key]
                if ending - state.base > 0xffffffff:
                    _fail('limit', 'NSA-NBZ relative offset exceeds its uint32 field')
                struct.pack_into('>III', metadata, member.state.fields_at, ending - state.base, stored, length)
                ending += stored
        if ending > MAX_ARCHIVE:
            _fail('limit', 'NSA-NBZ rebuilt archive exceeds 16 GiB')
        self._output(output)
        for start in range(0, len(metadata), CHUNK):
            self._check()
            _write(output, metadata[start:start + CHUNK])
        for block in self._blocks(source, state.base, state.size - state.base):
            self._check()
            _write(output, block)
        for member in index.members:
            if member.key in changes:
                stream, length, stored, expected = changes[member.key]
                actual, written = sha256(), 0
                for block in self._encoded_blocks(stream, length, member.state.method, actual):
                    if len(block) > stored - written:
                        _fail('conflict', 'NSA-NBZ replacement changed its encoded length')
                    self._check()
                    _write(output, block)
                    written += len(block)
                if written != stored or actual.digest() != expected:
                    _fail('conflict', 'NSA-NBZ replacement changed after planning')
        self._checked(source, index, config)
