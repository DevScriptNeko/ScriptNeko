# SPDX-License-Identifier: GPL-3.0-only
"""Bounded adaptive ERISA Nemesis decompressor for local Entis filedata."""
from collections import deque
from dataclasses import dataclass, field

from scriptneko.sdk import GameAssetError

ESCAPE = -1
RENORMALIZE = 8192
SHIFTS = (1, 3, 4, 5)
THRESHOLDS = (1, 8, 16, 32)
WINDOW_MASK = 65535
LIMIT = 8 * 1024**2


def fail(message):
    raise GameAssetError('erisa', message)


class Bits:
    def __init__(self, data, position=0):
        self.data = data
        self.position = position

    def get(self):
        position = self.position
        self.position += 1
        if position >= len(self.data) * 8:
            fail('ERISA entropy stream ended before its declared output')
        return (self.data[position >> 3] >> (7 - (position & 7))) & 1


@dataclass
class Distribution:
    symbols: list[int]
    frequencies: list[int]
    total: int
    children: dict = field(default_factory=dict)
    observations: dict = field(default_factory=dict)

    @classmethod
    def start(cls):
        return cls([*range(256), ESCAPE], [1] * 257, 257)

    @classmethod
    def inherit(cls, parent):
        items = [(s, n >> 4) for s, n in zip(parent.symbols, parent.frequencies) if n >= 16 and s != ESCAPE]
        items.append((ESCAPE, 1))
        symbols, frequencies = zip(*items)
        return cls(list(symbols), list(frequencies), sum(frequencies))

    def observe(self, index):
        symbol = self.symbols[index]
        frequency = self.frequencies[index] + 1
        destination = index
        while destination and self.frequencies[destination - 1] < frequency:
            destination -= 1
        self.frequencies.pop(index)
        self.symbols.pop(index)
        self.frequencies.insert(destination, frequency)
        self.symbols.insert(destination, symbol)
        self.total += 1
        if self.total >= RENORMALIZE:
            self.frequencies = [(n + 1) // 2 for n in self.frequencies]
            self.total = sum(self.frequencies)
            self.observations = {key: value // 2 for key, value in self.observations.items()}
        return symbol

    def learn(self, symbol):
        if len(self.symbols) >= 257:
            fail('ERISA probability model exceeded its symbol bound')
        self.symbols.append(symbol)
        self.frequencies.append(1)
        self.total += 1


class Interval:
    def __init__(self, data):
        self.bits = Bits(data, 32)
        self.code = int.from_bytes(data[:4], 'big')
        self.span = 65535

    def next_symbol(self, model):
        point = self.code * model.total // self.span
        if not 0 <= point < model.total:
            fail('ERISA arithmetic state exceeded its native interval')
        lower = 0
        for i, frequency in enumerate(model.frequencies):
            if point < lower + frequency:
                break
            lower += frequency
        self.code -= (self.span * lower + model.total - 1) // model.total
        self.span = self.span * frequency // model.total
        while self.span < 32768:
            self.span *= 2
            self.code = self.code * 2 + self.bits.get()
        self.code &= WINDOW_MASK
        return model.observe(i)


def context(root, recent, maximum):
    model = root
    for depth in range(maximum):
        bucket = recent[depth] >> SHIFTS[depth]
        child = model.children.get(bucket)
        if child is None:
            return model, depth, bucket
        model = child
    return model, maximum, None


def decompress(data, expected, cancellation=None):
    if type(data) is not bytes or not 4 <= len(data) <= LIMIT or not 0 < expected <= LIMIT:
        fail('ERISA member exceeds its supported compressed or expanded bound')
    interval = Interval(data)
    root = Distribution.start()
    positions = Distribution.start()
    phrase_lengths = Distribution.start()
    repeat_lengths = Distribution.start()
    recent = deque((0, 0, 0, 0), maxlen=4)
    positions_by_byte = [deque(maxlen=256) for _ in range(256)]
    window = bytearray(65536)
    output = bytearray()
    models = 0

    def emit(value):
        position = len(output) & WINDOW_MASK
        positions_by_byte[value].appendleft(position)
        window[position] = value
        output.append(value)
        recent.appendleft(value)

    next_check = 0
    while len(output) < expected:
        if cancellation is not None and len(output) >= next_check:
            cancellation.check()
            next_check = len(output) + 8192
        model, depth, _ = context(root, recent, 4)
        symbol = interval.next_symbol(model)
        if symbol == ESCAPE and model is not root:
            symbol = interval.next_symbol(root)
            if symbol != ESCAPE:
                model.learn(symbol)
        if symbol == ESCAPE:
            back = interval.next_symbol(positions)
            if back == ESCAPE:
                fail('ERISA end marker precedes the declared output length')
            run = interval.next_symbol(repeat_lengths if back == 0 else phrase_lengths)
            if run < 1 or len(output) + run > expected:
                fail('ERISA phrase exceeds its declared output')
            previous = recent[0]
            if back == 0:
                for _ in range(run):
                    emit(previous)
            else:
                candidates = positions_by_byte[previous]
                if len(candidates) < back:
                    fail('ERISA phrase refers outside its decoded history')
                start = candidates[back - 1]
                if window[start] != previous:
                    fail('ERISA phrase history has expired')
                for i in range(1, run + 1):
                    emit(window[(start + i) & WINDOW_MASK])
            continue

        emit(symbol)
        if models < 2048 and depth < 4:
            bucket = symbol >> SHIFTS[depth]
            seen = model.observations.get(bucket, 0) + 1
            model.observations[bucket] = seen
            if seen >= THRESHOLDS[depth]:
                parent, _, missing = context(root, recent, depth + 1)
                if missing is not None:
                    parent.children[missing] = Distribution.inherit(model)
                    models += 1
    return bytes(output)
