# SPDX-License-Identifier: GPL-3.0-only
"""Bounded reverse CRILAYLA bitstreams, without the optional CRI ciphers."""

from collections import deque
import struct

from scriptneko.sdk import GameAssetError


MAGIC = b'CRILAYLA'
HEADER = struct.Struct('<8sII')
PREFIX = 256
MAXIMUM = 64 * 1024**2
WINDOW = 8194


def fail(message):
    raise GameAssetError('crilayla', message)


def header(raw, size):
    if len(raw) < HEADER.size:
        fail('Missing CRILAYLA header')
    magic, length, packed = HEADER.unpack_from(raw)
    if magic != MAGIC or not 0 < length <= MAXIMUM - PREFIX or size != HEADER.size + packed + PREFIX:
        fail('Invalid CRILAYLA encoded and decoded lengths')
    return length, packed


class Reader:
    def __init__(self, raw, packed):
        self.data = raw
        self.cursor = HEADER.size + packed
        self.buffer = self.count = 0

    def bits(self, width):
        if self.count < width:
            while self.count < width:
                self.cursor -= 1
                if self.cursor < HEADER.size:
                    fail('Truncated CRILAYLA bitstream')
                self.buffer = (self.buffer << 8) | self.data[self.cursor]
                self.count += 8
        self.count -= width
        value = self.buffer >> self.count
        self.buffer &= (1 << self.count) - 1
        return value


class Writer:
    def __init__(self):
        self.data = bytearray()
        self.buffer = self.count = 0

    def bits(self, value, width):
        self.buffer = (self.buffer << width) | value
        self.count += width
        while self.count >= 8:
            self.count -= 8
            self.data.append(self.buffer >> self.count)
            self.buffer &= (1 << self.count) - 1

    def finish(self):
        if self.count:
            self.data.append(self.buffer << (8 - self.count))
        self.data.reverse()
        return self.data


def unpack(raw, check=lambda: None):
    length, packed = header(raw, len(raw))
    check()
    try:
        from .cri_accel import inflate
        error, result = inflate(memoryview(raw)[HEADER.size:HEADER.size + packed], length)
    except ImportError:
        pass
    else:
        check()
        if error:
            fail(('Truncated CRILAYLA bitstream', 'CRILAYLA match is outside its decoded history',
                  'CRILAYLA match overruns its decoded extent',
                  'Unexpected data after the CRILAYLA terminal padding')[error - 1])
        return raw[-PREFIX:] + result[::-1].tobytes()
    reader = Reader(raw, packed)
    data = bytearray()
    checkpoint = 0
    while len(data) < length:
        if len(data) >= checkpoint:
            check()
            checkpoint = len(data) + 65536
        if reader.bits(1) == 0:
            data.append(reader.bits(8))
            continue
        distance = reader.bits(13) + 3
        if distance > len(data):
            fail('CRILAYLA match is outside its decoded history')
        count = 3
        width = 2
        while True:
            value = reader.bits(width)
            count += value
            if count > length - len(data):
                fail('CRILAYLA match overruns its decoded extent')
            if value < (1 << width) - 1:
                break
            width = {2: 3, 3: 5}.get(width, 8)
        if count <= distance:
            start = len(data) - distance
            data.extend(data[start:start + count])
        else:
            block = data[-distance:]
            repeat, remainder = divmod(count, distance)
            data.extend(block * repeat + block[:remainder])
    if reader.buffer or any(raw[HEADER.size:reader.cursor]):
        fail('Unexpected data after the CRILAYLA terminal padding')
    return raw[-PREFIX:] + bytes(reversed(data))


def pack(raw, check=lambda: None):
    if not PREFIX < len(raw) <= MAXIMUM:
        fail('CRILAYLA input exceeds its bounded decoded extent')
    data = raw[PREFIX:][::-1]
    writer = Writer()
    starts = {}
    cursor = checkpoint = 0
    while cursor < len(data):
        if cursor >= checkpoint:
            check()
            checkpoint = cursor + 65536
        maximum = min(1024, len(data) - cursor)
        reference = data[cursor:cursor + maximum]
        best_length, best_offset = 2, 0
        for attempt, start in enumerate(reversed(starts.get(reference[:3], ()))):
            distance = cursor - start
            if distance < 3:
                continue
            if distance > WINDOW or attempt >= 8:
                break
            if maximum >= 3 and data[start:start + maximum] == reference:
                best_length, best_offset = maximum, distance
                break
            if maximum <= best_length or data[start:start + best_length + 1] != reference[:best_length + 1]:
                continue
            low, high = best_length + 1, maximum
            while low < high:
                middle = (low + high + 1) // 2
                if data[start:start + middle] == reference[:middle]:
                    low = middle
                else:
                    high = middle - 1
            best_length, best_offset = low, distance
        if best_length == 2:
            writer.bits(data[cursor], 9)
            span = 1
        else:
            writer.bits(1, 1)
            writer.bits(best_offset - 3, 13)
            remaining = best_length - 3
            width = 2
            while True:
                amount = min(remaining, (1 << width) - 1)
                writer.bits(amount, width)
                if amount < (1 << width) - 1:
                    break
                remaining -= amount
                width = {2: 3, 3: 5}.get(width, 8)
            span = best_length
        for position in range(cursor, cursor + span):
            expired = position - WINDOW
            if expired >= 0:
                old_key = data[expired:expired + 3]
                old = starts[old_key]
                old.popleft()
                if not old:
                    del starts[old_key]
            starts.setdefault(data[position:position + 3], deque()).append(position)
        cursor += span
    encoded = writer.finish()
    return HEADER.pack(MAGIC, len(data), len(encoded)) + encoded + raw[:PREFIX]
