# SPDX-License-Identifier: GPL-3.0-only
"""Private single-CAB UnityFS storage for Circus, with unchanged packed blocks."""

from dataclasses import dataclass, replace
from tempfile import SpooledTemporaryFile
import re
import struct

from scriptneko.sdk import GameAssetError

from .archive import _size, _write, MAX_COUNT
from .extended_bundle import PlainUnityFSArchiveCodec, VARIANT
from .lz4_block import literals
from .projection import Projection


MAX_NODE = 4096 * 1024**2
BLOCK = 128 * 1024
HEADER = struct.Struct('>QIII')
STORAGE = struct.Struct('>IIH')
NODE = struct.Struct('>qqI')
CONFIG = {'variant': VARIANT}


@dataclass(frozen=True)
class Patch:
    start: int
    end: int
    stream: object
    offset: int


def fail(code, message):
    raise GameAssetError(code, message)


def pack(raw):
    try:
        from lz4.block import compress
    except ImportError:
        return literals(raw)
    return compress(raw, mode="high_compression", compression=3, store_size=False)


class CircusBundle(PlainUnityFSArchiveCodec):
    def inspect(self, source, config=CONFIG):
        result = self._inspect(source, config, private_node_limit=MAX_NODE)
        state = result.state
        if (state.format != 6 or state.flags != 0x43 or any(state.metadata[:16]) or state.header_padding or state.data_padding
                or len(state.nodes) != 1 or not state.blocks):
            fail('variant', 'Circus requires one unprotected UnityFS6 LZ4HC CAB node')
        player, position = self._string(source, 12)
        engine, _ = self._string(source, position)
        node = state.nodes[0]
        if (player != b'5.x.x' or engine != b'5.5.0f3' or node.offset != 0 or node.size != state.expanded
                or node.flags != 4 or not re.fullmatch(rb'CAB-[0-9a-f]{32}', node.name)):
            fail('variant', 'Expected the exact Circus Unity player and CAB descriptor')
        if any(block.flags != 3 or not 0 < block.expanded <= BLOCK for block in state.blocks):
            fail('variant', 'Circus native data blocks must retain their bounded LZ4HC flags')
        return result

    def _decode(self, raw, expected, method, limit):
        if method != 3:
            return super()._decode(raw, expected, method, limit)
        if not 0 < expected <= limit:
            fail('limit', 'Circus LZ4HC output exceeds the selected bound')
        try:
            from lz4.block import LZ4BlockError, decompress
        except ImportError:
            return super()._decode(raw, expected, method, limit)
        self._check()
        try:
            expanded = decompress(raw, uncompressed_size=expected)
        except LZ4BlockError as error:
            raise GameAssetError('compression', 'Invalid native Circus LZ4HC block') from error
        if len(expanded) != expected:
            fail('compression', 'Circus LZ4HC block did not match its declared output size')
        self._check()
        return expanded

    def block(self, source, block):
        raw = self._read(source, block.physical, block.stored)
        return self._decode(raw, block.expanded, 3, BLOCK)

    @staticmethod
    def rebuilt_nodes(state, total):
        return (replace(state.nodes[0], size=total),)

    def rebuild_blocks(self, source, state, patches, output, new_node=None):
        self._output(source, output)
        if new_node is not None and patches:
            fail('contract', 'Select either whole inner rewrite or localized texture ranges')
        total = state.expanded if new_node is None else _size(new_node)
        if not state.expanded <= total <= MAX_NODE:
            fail('limit', 'Circus rebuilt CAB exceeds its selected private bound')
        if (any(p.start < 0 or p.start >= p.end or p.end > state.expanded for p in patches)
                or any(a.end > b.start for a, b in zip(patches, patches[1:]))):
            fail('bounds', 'Circus texture replacement ranges overlap or exceed the CAB')
        if not patches and new_node is None:
            for raw in self._blocks(source, 0, state.size):
                _write(output, raw)
            return
        with SpooledTemporaryFile(max_size=2 * 1024**2) as spool:
            table, parts, pending = [], [], 0

            def append(stream, start, count):
                if parts and parts[-1][0] is stream and parts[-1][1] + parts[-1][2] == start:
                    _, before, stored = parts.pop()
                    parts.append((stream, before, stored + count))
                else:
                    parts.append((stream, start, count))

            def changed(raw):
                result = pack(raw)
                if self._decode(result, len(raw), 3, BLOCK) != raw:
                    fail('compression', 'Circus replacement block did not round-trip')
                table.append((len(raw), len(result), 3))
                offset = spool.tell()
                _write(spool, result)
                append(spool, offset, len(result))

            for block in state.blocks:
                self._check()
                start, end = block.virtual, block.virtual + block.expanded
                while pending < len(patches) and patches[pending].end <= start:
                    pending += 1
                if new_node is not None:
                    baseline = self.block(source, block)
                    candidate = self._read(new_node, start, block.expanded)
                    if candidate != baseline:
                        changed(candidate)
                        continue
                elif pending < len(patches) and patches[pending].start < end:
                    baseline = self.block(source, block)
                    candidate = bytearray(baseline)
                    for ordinal in range(pending, len(patches)):
                        patch = patches[ordinal]
                        if patch.start >= end:
                            break
                        begin, stop = max(patch.start, start), min(patch.end, end)
                        replacement = self._read(patch.stream, patch.offset + begin - patch.start, stop - begin)
                        candidate[begin - start:stop - start] = replacement
                    if candidate != baseline:
                        changed(bytes(candidate))
                        continue
                table.append((block.expanded, block.stored, block.flags))
                append(source, block.physical, block.stored)
            for offset in range(state.expanded, total, BLOCK):
                changed(self._read(new_node, offset, min(BLOCK, total - offset)))
            if len(table) > MAX_COUNT:
                fail('limit', 'Circus rebuilt block directory exceeds its bounded count')
            nodes = self.rebuilt_nodes(state, total)
            metadata = (bytes(16) + struct.pack('>I', len(table)) + b''.join(STORAGE.pack(*b) for b in table)
                        + struct.pack('>I', len(nodes)) + b''.join(
                            NODE.pack(node.offset, node.size, node.flags) + node.name + b'\x00' for node in nodes))
            encoded = pack(metadata)
            prefix = bytearray(state.prefix)
            length = len(prefix) + len(encoded) + sum(part[2] for part in parts)
            HEADER.pack_into(prefix, state.size_field, length, len(encoded), len(metadata), state.flags)
            projected = Projection([(bytes(prefix), 0, len(prefix)), (encoded, 0, len(encoded)), *parts])
            checked = self.inspect(projected).state
            if (checked.size != length or checked.nodes != nodes
                    or tuple((b.expanded, b.stored, b.flags) for b in checked.blocks) != tuple(table)):
                fail('bounds', 'Circus native plan changed its declared archive structure')
            for raw in self._blocks(projected, 0, length):
                _write(output, raw)
