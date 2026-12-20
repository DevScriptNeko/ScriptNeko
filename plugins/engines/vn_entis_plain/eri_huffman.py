# SPDX-License-Identifier: GPL-3.0-only
"""Adaptive sibling-ordered ERINA Huffman symbols and zero runs."""
from bisect import bisect_left

from scriptneko.sdk import GameAssetError

ROOT = 512
ESCAPE = -1
EMPTY = -2
WEIGHT_LIMIT = 16384


def fail(message):
    raise GameAssetError('erina', message)


class Tree:
    """Two adjacent child slots encode each native branch."""
    def __init__(self):
        self.first = ROOT
        self.weights = [0] * (ROOT + 1)
        self.parents = [-1] * (ROOT + 1)
        self.links = [None] * (ROOT + 1)
        self.symbols = [EMPTY] * (ROOT + 1)

    def parent_links(self, slot):
        link = self.links[slot]
        if link is not None:
            self.parents[link] = self.parents[link + 1] = slot

    def recount(self, slot):
        link = self.links[slot]
        if link is None:
            fail('ERINA adaptive tree has a leaf in a parent slot')
        self.weights[slot] = self.weights[link] + self.weights[link + 1]

    def normalize(self, slot):
        weights, parents, links, symbols = self.weights, self.parents, self.links, self.symbols
        while slot < ROOT:
            higher = slot
            if slot + 1 < ROOT and weights[slot + 1] < weights[slot]:
                # The sibling order is still intact above the changed slot.
                higher = bisect_left(weights, weights[slot], slot + 1, ROOT) - 1
            if higher != slot:
                weights[slot], weights[higher] = weights[higher], weights[slot]
                links[slot], links[higher] = links[higher], links[slot]
                symbols[slot], symbols[higher] = symbols[higher], symbols[slot]
                self.parent_links(slot)
                self.parent_links(higher)
            slot = parents[higher]
            if slot < 0:
                fail('ERINA adaptive tree lost a parent')
            link = links[slot]
            if link is None:
                fail('ERINA adaptive tree has a leaf in a parent slot')
            weights[slot] = weights[link] + weights[link + 1]

    def add(self, symbol):
        weights, parents, links, symbols = self.weights, self.parents, self.links, self.symbols
        if self.first == 0:
            slot = 1 if symbols[0] == ESCAPE else 0
            if links[slot] is not None:
                fail('ERINA full tree has no symbol slot')
            symbols[slot] = symbol
            return
        self.first -= 2
        slot = self.first
        weights[slot] = 1
        symbols[slot] = symbol
        links[slot] = None
        if links[ROOT] is None:
            weights[slot + 1] = 1
            symbols[slot + 1] = ESCAPE
            links[ROOT] = slot
            parents[slot] = parents[slot + 1] = ROOT
            self.recount(ROOT)
            return
        old = slot + 2
        if links[old] is not None:
            fail('ERINA least-weight slot is not a leaf')
        weights[slot + 1] = weights[old]
        symbols[slot + 1] = symbols[old]
        links[slot + 1] = None
        links[old] = slot
        symbols[old] = EMPTY
        parents[slot] = parents[slot + 1] = old
        self.recount(old)
        self.normalize(old)

    def shrink(self):
        pending = [((self.weights[i] + 1) // 2, None, self.symbols[i])
                   for i in range(self.first, ROOT) if self.links[i] is None]
        cursor = self.first
        while len(pending) > 1:
            a, b = pending.pop(0), pending.pop(0)
            self.weights[cursor], self.links[cursor], self.symbols[cursor] = a
            self.weights[cursor + 1], self.links[cursor + 1], self.symbols[cursor + 1] = b
            merged = (a[0] + b[0], cursor, EMPTY)
            index = bisect_left(pending, merged[0], key=lambda row: row[0])
            pending.insert(index, merged)
            cursor += 2
        if cursor != ROOT:
            fail('ERINA adaptive rebuild produced an invalid node count')
        self.weights[ROOT], self.links[ROOT], self.symbols[ROOT] = pending.pop()
        for slot in range(self.first, ROOT + 1):
            self.parent_links(slot)

    def read(self, bits, gamma_limit=0):
        links = self.links
        if links[ROOT] is not None:
            slot = ROOT
            depth = 0
            while (link := links[slot]) is not None:
                slot = link + bits.take()
                depth += 1
                if depth > 256:
                    fail('ERINA adaptive tree exceeds its bit depth')
            symbol = self.symbols[slot]
            self.weights[slot] += 1
            self.normalize(slot)
            if self.weights[ROOT] >= WEIGHT_LIMIT:
                self.shrink()
            if symbol != ESCAPE:
                return symbol
        symbol = bits.gamma(gamma_limit) if gamma_limit else bits.take(8)
        self.add(symbol)
        return symbol


class Coefficients:
    def __init__(self, bits, maximum):
        self.bits = bits
        self.maximum = maximum
        self.run = 0
        self.previous = 0
        self.models = {}
        self.run_model = Tree()
        self.operations = Tree()

    def operation(self):
        return self.operations.read(self.bits)

    def read(self, count):
        result = bytearray()
        while len(result) < count:
            if self.run:
                consume = min(count - len(result), self.run)
                result.extend(bytes(consume))
                self.run -= consume
                continue
            tree = self.models.get(self.previous)
            if tree is None:
                tree = self.models[self.previous] = Tree()
            self.previous = tree.read(self.bits)
            result.append(self.previous)
            if self.previous == 0:
                self.run = self.run_model.read(self.bits, self.maximum) - 1
        return result
