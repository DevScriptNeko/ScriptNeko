"""Original immutable virtual write plan. SPDX-License-Identifier: GPL-3.0-only"""
from scriptneko.sdk import GameAssetError


class Projection:
    def __init__(self, parts):
        self.parts = tuple(parts)
        self.position = 0
        self.size = sum(count for _, _, count in parts)
    def tell(self):
        return self.position
    def seek(self, value, whence=0):
        if type(value) is not int or whence not in (0, 1, 2):
            raise GameAssetError("stream", "Invalid Unity write-plan seek")
        target = value + (self.position if whence == 1 else self.size if whence == 2 else 0)
        if target < 0:
            raise GameAssetError("stream", "Negative Unity write-plan position")
        self.position = target
        return target
    def read(self, count=-1):
        if type(count) is not int or not 0 <= count <= 65536:
            raise GameAssetError("stream", "Unity write-plan reads must be bounded")
        result, cursor = bytearray(), 0
        for source, offset, size in self.parts:
            end = cursor + size
            if len(result) == count or self.position >= self.size:
                break
            if cursor <= self.position < end:
                amount = min(count - len(result), end - self.position)
                local = self.position - cursor
                if type(source) is bytes:
                    raw = source[offset + local:offset + local + amount]
                else:
                    source.seek(offset + local)
                    raw = source.read(amount)
                if type(raw) is not bytes or len(raw) != amount:
                    raise GameAssetError("stream", "Unity immutable plan input changed")
                result.extend(raw)
                self.position += amount
            cursor = end
        return bytes(result)
