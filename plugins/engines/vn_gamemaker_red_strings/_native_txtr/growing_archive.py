# SPDX-License-Identifier: GPL-3.0-only
"""Separate GM15 TXTR8 append route with exact final AUDO pointer relocation.

Format facts: UndertaleModTool f43e12c445c37d50dc6244caa12ccab232983f3f,
EmbeddedAudio/Sound models (GPL). Original implementation, no copied game code.
Only native PNG descriptors and final AUDO entry pointers are relocated.
"""
from hashlib import sha256
from io import BytesIO
import struct
from scriptneko.sdk import ArchiveIndex, ArchiveMember
from .prefix_archive import (FixedPrefixArchive8, _Record, _IndexBound, CHUNK,
                             _empty_output, _closed_output, _write, _size, _separate)
from .prefix_wire import MAX_PNG, mapping, png_info, require

ID = 'vn_gamemaker_txtr:form-txtr8-native-growth'
VARIANT = 'red-strings-gm15-txtr8-append-final-audo-relocate-v1'
MAX_FILE = 512 * 1024**2


class GrowingArchive8(FixedPrefixArchive8):
    codec_id = ID
    variant = VARIANT

    def audo(self, source, chunk, size):
        _, _, start, end = chunk
        require(start + 4 <= end, 'bounds', 'Native AUDO count is truncated')
        count, = struct.unpack('<I', self._read(source, start, 4, size))
        require(count <= 4096 and start + 4 + count * 4 <= end, 'limit', 'Native AUDO table exceeds its bound')
        pointers = struct.unpack('<' + 'I' * count, self._read(source, start + 4, count * 4, size)) if count else ()
        require(tuple(sorted(set(pointers))) == pointers, 'variant', 'Native AUDO entries must be distinct and ordered')
        table_end = start + 4 + count * 4
        entries = []
        previous = table_end
        for pointer in pointers:
            require(previous <= pointer <= end - 4 and pointer % 4 == 0, 'bounds', 'Native AUDO entry overlaps its table or preceding entry')
            length, = struct.unpack('<I', self._read(source, pointer, 4, size))
            require(length <= 128 * 1024**2 and pointer + 4 + length <= end, 'bounds', 'Native AUDO payload exceeds its exact extent')
            entries.append((pointer, length))
            previous = pointer + 4 + length
        return tuple(entries)

    def sound_ids(self, source, chunks, audio_count, size):
        by_name = {c[0]: c for c in chunks}
        require('SOND' in by_name, 'variant', 'Reviewed native SOND table is required')
        _, _, start, end = by_name['SOND']
        require(start + 4 <= end, 'bounds', 'Native SOND count is truncated')
        count, = struct.unpack('<I', self._read(source, start, 4, size))
        require(count <= 4096 and start + 4 + count * 40 == end, 'variant', 'Only contiguous GM15 native SOND36 records are admitted')
        if not count:
            return
        require('STRG' in by_name, 'variant', 'Native sound names require their STRG table')
        _, _, strings_start, strings_end = by_name['STRG']
        n, = struct.unpack('<I', self._read(source, strings_start, 4, size))
        require(n <= 100000 and strings_start + 4 + n * 4 <= strings_end, 'bounds', 'Native STRG table exceeds its chunk')
        pointers = struct.unpack('<' + 'I' * n, self._read(source, strings_start + 4, n * 4, size)) if n else ()
        characters = {0}
        for pointer in pointers:
            require(strings_start + 4 + n * 4 <= pointer <= strings_end - 5, 'bounds', 'Native string entry is outside STRG')
            length, = struct.unpack('<I', self._read(source, pointer, 4, size))
            require(length <= 1024**2 and pointer + 5 + length <= strings_end, 'bounds', 'Native sound name extent is invalid')
            require(self._read(source, pointer + 4 + length, 1, size) == b'\0', 'variant', 'Native STRG string lacks its terminator')
            characters.add(pointer + 4)
        table_end = start + 4 + count * 4
        records = struct.unpack('<' + 'I' * count, self._read(source, start + 4, count * 4, size))
        require(records == tuple(table_end + i * 36 for i in range(count)), 'variant', 'Native SOND record pointers differ from GM15 layout')
        for pointer in records:
            name, flags, kind, filename, _, _, _, group, audio_id = struct.unpack('<5I2f2i', self._read(source, pointer, 36, size))
            require(name in characters and kind in characters and filename in characters,
                    'bounds', 'Native sound string references do not resolve in STRG')
            require(flags & 0x64 == 0x64 and group == 0 and -1 <= audio_id < audio_count,
                    'variant', 'Only the reviewed regular default-group audio ID references are admitted')

    def _parse(self, source, size, digest):
        require(16 <= size <= MAX_FILE, 'limit', 'Growing native FORM exceeds512MiB')
        root = self._read(source, 0, 8, size)
        require(root[:4] == b'FORM' and struct.unpack_from('<I', root, 4)[0] == size - 8, 'variant', 'Expected an exact native FORM extent')
        chunks, at = [], 8
        while at < size:
            require(len(chunks) < 512 and at <= size - 8, 'bounds', 'Native chunk header exceeds FORM')
            header = self._read(source, at, 8, size)
            length, = struct.unpack_from('<I', header, 4)
            require(at + 8 + length <= size and all(0x21 <= b <= 0x7e for b in header[:4]), 'bounds', 'Native chunk extent is invalid')
            chunks.append((header[:4].decode('ascii'), at, at + 8, at + 8 + length))
            at += 8 + length
        require(at == size and len({c[0] for c in chunks}) == len(chunks), 'variant', 'Native chunks must be unique and cover FORM')
        require(chunks[0][0] == 'GEN8' and tuple(c[0] for c in chunks[-2:]) == ('TXTR', 'AUDO'), 'variant', 'Only final TXTR/AUDO relocation is qualified')
        gen8 = chunks[0]
        require(gen8[3] - gen8[2] >= 60, 'bounds', 'Native GEN8 scalars are truncated')
        require(self._read(source, gen8[2] + 1, 1, size) == b'\x0f' and struct.unpack('<4I', self._read(source, gen8[2] + 44, 16, size)) == (1, 0, 0, 505), 'variant', 'Only the reviewed GM15/1.0.0.505 source is admitted')
        txtr, audio = chunks[-2:]
        entries = self.audo(source, audio, size)
        self.sound_ids(source, chunks, len(entries), size)
        body, end = txtr[2:]
        count, = struct.unpack('<I', self._read(source, body, 4, size))
        require(2 <= count <= 70 and body + 4 + count * 12 <= end, 'limit', 'Native TXTR8 table exceeds its chunk')
        pointers = struct.unpack('<' + 'I' * count, self._read(source, body + 4, count * 4, size))
        first = body + 4 + count * 4
        require(pointers == tuple(first + i * 8 for i in range(count)), 'variant', 'Only contiguous TXTR8 descriptors are admitted')
        records, members, extents = [], [], []
        for ordinal, pointer in enumerate(pointers):
            flags, image = struct.unpack('<II', self._read(source, pointer, 8, size))
            require(flags == 0 and first + count * 8 <= image < end and image % 128 == 0, 'variant', 'Invalid native TXTR8 payload reference')
            raw = self._read(source, image, min(MAX_PNG, end - image), size)
            width, height, extent, _ = png_info(raw, self.check, allow_tail=True)
            require(width <= 2048 and height <= 2048, 'limit', 'Growing native atlases are bounded to2048 per axis')
            record = _Record(image, extent, width, height, image + extent, sha256(raw[:extent]).hexdigest())
            records.append(record); extents.append((image, image + extent))
            members.append(ArchiveMember('texture-' + str(ordinal), 'textures/' + str(ordinal).zfill(5) + '.png', extent, record))
        ordered = sorted(extents)
        require(all(a[1] <= b[0] for a, b in zip(ordered, ordered[1:])), 'bounds', 'Native PNG payloads alias or overlap')
        return ArchiveIndex(ID, tuple(members), _IndexBound(size, digest, tuple(records), tuple(chunks)))

    def rebuild(self, source, index, replacements, output, config):
        baseline = self._facts(index); selected = self._config(config); _empty_output(source, output)
        targets = dict(mapping(replacements, 70)); facts = {row[0]: row for row in baseline[1]}
        require(set(targets) <= set(facts), 'unknown_member', 'Unknown native atlas replacement')
        primary = None
        try:
            with self._snapshot(source, (baseline[2], baseline[3])) as (private, size, digest):
                require(self._facts(self._parse(private, size, digest)) == baseline, 'source_changed', 'Native atlas snapshot differs')
                changes = {}; captured = 0
                for key, incoming in targets.items():
                    _separate(source, incoming); _separate(output, incoming)
                    length = _size(incoming)
                    require(57 <= length <= MAX_PNG, 'limit', 'Native PNG replacement exceeds32MiB')
                    captured += length
                    require(captured <= MAX_FILE, 'limit', 'Captured native PNG targets exceed512MiB')
                    raw = self._target(incoming, length)
                    record = facts[key][3]
                    if sha256(raw).hexdigest() == record[5]:
                        continue
                    width, height, extent, new_chunks = png_info(raw, self.check)
                    require((width, height, extent) == (record[2], record[3], length), 'geometry', 'Native atlas canvas changed')
                    original = self._read(private, record[0], record[1], size)
                    old_chunks = png_info(original, self.check)[3]
                    require(tuple(original[a:z] for kind, a, z in old_chunks if kind != b'IDAT') == tuple(raw[a:z] for kind, a, z in new_chunks if kind != b'IDAT'), 'metadata', 'Native non-image PNG chunks changed')
                    changes[key] = raw
                if not changes:
                    private.seek(0)
                    for at in range(0, size, CHUNK):
                        self.check(); _write(output, private.read(min(CHUNK, size - at)))
                    _closed_output(output, size)
                    return
                txtr, audio = index.state.chunks[-2:]
                private.seek(0); before = bytearray(private.read(audio[1]))
                private.seek(audio[1]); tail = bytearray(private.read(size - audio[1]))
                count, = struct.unpack_from('<I', before, txtr[2])
                descriptors = struct.unpack_from('<' + 'I' * count, before, txtr[2] + 4)
                for ordinal, member in enumerate(index.members):
                    if member.key not in changes:
                        continue
                    before.extend(bytes((-len(before)) % 128))
                    offset = len(before); before.extend(changes[member.key])
                    struct.pack_into('<I', before, descriptors[ordinal] + 4, offset)
                before.extend(bytes((-len(before)) % 4))
                delta = len(before) - audio[1]
                require(0 < delta and len(before) + len(tail) <= MAX_FILE, 'limit', 'Native atlas growth exceeds512MiB')
                audio_count, = struct.unpack_from('<I', tail, 8)
                for ordinal in range(audio_count):
                    at = 12 + ordinal * 4
                    pointer, = struct.unpack_from('<I', tail, at)
                    struct.pack_into('<I', tail, at, pointer + delta)
                struct.pack_into('<I', before, txtr[1] + 4, len(before) - txtr[2])
                struct.pack_into('<I', before, 4, len(before) + len(tail) - 8)
                result = bytes(before) + bytes(tail)
                fresh = self._parse(BytesIO(result), len(result), sha256(result).hexdigest())
                require(len(fresh.members) == len(index.members), 'metadata', 'Native atlas count changed')
                for old, new in zip(index.members, fresh.members, strict=True):
                    wanted = sha256(changes[old.key]).hexdigest() if old.key in changes else old.state.digest
                    require((old.key, old.name) == (new.key, new.name) and new.state.digest == wanted, 'image', 'Fresh native atlas payload differs')
                require(self._facts(index) == baseline and self._config(config) == selected, 'snapshot', 'Native archive authority changed')
                for at in range(0, len(result), CHUNK):
                    self.check(); _write(output, result[at:at + CHUNK])
                _closed_output(output, len(result))
        except BaseException as error:
            primary = error
            raise
        finally:
            self._close_public(index, baseline, config, selected, primary)
