# SPDX-License-Identifier: GPL-3.0-only
"""Bounded streaming LZMA storage for native Oxenfree scene bundles."""

from contextlib import contextmanager
from tempfile import TemporaryFile
import lzma
import struct

from scriptneko.sdk import GameAssetError

from .archive import _size, _write
from .extended_bundle import PlainUnityFSArchiveCodec, VARIANT
from .projection import Projection
from .lz4_block import literals as pack

HEADER=struct.Struct(">QIII")
NODE=struct.Struct(">qqI")
STORAGE=struct.Struct(">IIH")


CONFIG = {'variant': VARIANT}
UNITY = '6000.0.59f2'
MAX_EXPANDED = 400 * 1024**2
MAX_PACKED = 160 * 1024**2
CHUNK = 1024**2


def fail(code, message):
    raise GameAssetError(code, message)


def filters(properties):
    if len(properties) != 5 or properties[0] >= 225:
        fail('compression', 'Invalid Oxenfree native LZMA properties')
    value = properties[0]
    lc, quotient = value % 9, value // 9
    lp, pb = quotient % 5, quotient // 5
    size, = struct.unpack_from('<I', properties, 1)
    if lc + lp > 4 or not 4096 <= size <= 64 * 1024**2:
        fail('compression', 'Oxenfree LZMA dictionary exceeds its bounded window')
    return [{'id': lzma.FILTER_LZMA1, 'dict_size': size, 'lc': lc, 'lp': lp, 'pb': pb, 'mode': lzma.MODE_FAST}]


class OxenfreeSceneBundle(PlainUnityFSArchiveCodec):
    @staticmethod
    def _block_limit(method):
        return MAX_EXPANDED if method == 1 else PlainUnityFSArchiveCodec._block_limit(method)

    @staticmethod
    def _stored_block_limit(method):
        return MAX_PACKED if method == 1 else PlainUnityFSArchiveCodec._stored_block_limit(method)

    def inspect(self, source, config=CONFIG):
        index = self._inspect(source, config, private_node_limit=MAX_EXPANDED)
        s = index.state
        if (s.format != 8 or s.flags != 0x243 or len(s.blocks) != 1 or not s.nodes
                or s.blocks[0].flags != 0x41 or s.blocks[0].expanded <= 32 * 1024**2
                or s.blocks[0].stored < 6 or any(s.metadata[:16]) or any(s.header_padding) or any(s.data_padding)):
            fail('variant', 'Expected an exact plain Oxenfree UnityFS8 large LZMA scene')
        player, offset = self._string(source, 12)
        engine, _ = self._string(source, offset)
        if player != b'5.x.x' or engine != UNITY.encode('ascii'):
            fail('variant', 'Oxenfree scene requires the exact Unity 6000.0.59f2 player')
        for node in s.nodes:
            try:
                name = node.name.decode('ascii')
            except UnicodeError as error:
                raise GameAssetError('metadata', 'Oxenfree scene nodes require ASCII names') from error
            if not name or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_./-' for c in name):
                fail('metadata', 'Invalid native Oxenfree scene name')
        filters(self._read(source, s.blocks[0].physical, 5))
        return index

    @contextmanager
    def expanded(self, source, index):
        state = index.state
        block = state.blocks[0]
        props = self._read(source, block.physical, 5)
        filters(props)
        decoder = lzma.LZMADecompressor(format=lzma.FORMAT_ALONE, memlimit=96 * 1024**2)
        count = 0
        with TemporaryFile(mode='w+b') as expanded:
            def emit(data):
                nonlocal count
                if len(data) > block.expanded - count:
                    fail('compression', 'Oxenfree LZMA output overran its known decoded extent')
                _write(expanded, data)
                count += len(data)
            try:
                emit(decoder.decompress(props + struct.pack('<Q', block.expanded), max_length=CHUNK))
                for chunk in self._blocks(source, block.physical + 5, block.stored - 5):
                    self._check()
                    if decoder.eof:
                        fail('compression', 'Trailing bytes after native Oxenfree LZMA stream')
                    emit(decoder.decompress(chunk, max_length=CHUNK))
                    while not decoder.needs_input and not decoder.eof:
                        self._check()
                        emit(decoder.decompress(b'', max_length=CHUNK))
            except lzma.LZMAError as error:
                raise GameAssetError('compression', 'Invalid native Oxenfree LZMA stream') from error
            if count != block.expanded or not decoder.eof or decoder.unused_data:
                fail('compression', 'Oxenfree LZMA stream did not close at its exact decoded extent')
            expanded.seek(0)
            yield expanded

    def write_scene(self, source, index, expanded, output):
        self._output(source, output)
        state = index.state
        block = state.blocks[0]
        props = self._read(source, block.physical, 5)
        if _size(expanded) != block.expanded:
            fail('geometry', 'Oxenfree scene patch must preserve its complete decoded extent')
        with TemporaryFile(mode='w+b') as compressed:
            encoder = lzma.LZMACompressor(format=lzma.FORMAT_ALONE, filters=filters(props))
            header = bytearray()

            def emit(part):
                if len(header) < 13:
                    missing = 13 - len(header)
                    header.extend(part[:missing])
                    part = part[missing:]
                    if len(header) == 13 and header[:5] != props:
                        fail('compression', 'Oxenfree rebuilt LZMA properties differ from the original')
                _write(compressed, part)
                if compressed.tell() + 5 > MAX_PACKED:
                    fail('limit', 'Oxenfree rebuilt LZMA stream exceeds its private stored budget')

            for raw in self._blocks(expanded, 0, block.expanded):
                self._check()
                emit(encoder.compress(raw))
            emit(encoder.flush())
            packed = compressed.tell() + 5
            metadata = bytes(16) + struct.pack('>I', 1) + STORAGE.pack(block.expanded, packed, block.flags)
            metadata += struct.pack('>I', len(state.nodes)) + b''.join(
                NODE.pack(item.offset, item.size, item.flags) + item.name + b'\x00' for item in state.nodes)
            encoded = pack(metadata)
            head = bytearray(state.prefix)
            padding = bytes((-(len(head) + len(state.header_padding) + len(encoded))) % 16)
            length = len(head) + len(state.header_padding) + len(encoded) + len(padding) + packed
            HEADER.pack_into(head, state.size_field, length, len(encoded), len(metadata), state.flags)
            plan = Projection([(bytes(head), 0, len(head)), (state.header_padding, 0, len(state.header_padding)),
                               (encoded, 0, len(encoded)), (padding, 0, len(padding)),
                               (props, 0, len(props)), (compressed, 0, packed - 5)])
            verified = self.inspect(plan)
            if verified.state.nodes != state.nodes:
                fail('metadata', 'Oxenfree write plan changed the native scene node directory')
            with self.expanded(plan, verified) as decoded:
                # Compare the complete result before publishing the rebuilt archive.
                for at in range(0, block.expanded, CHUNK):
                    amount = min(CHUNK, block.expanded - at)
                    if self._read(expanded, at, amount) != self._read(decoded, at, amount):
                        fail('compression', 'Oxenfree rebuilt LZMA output differs from the prepared scene')
            for raw in self._blocks(plan, 0, length):
                _write(output, raw)
