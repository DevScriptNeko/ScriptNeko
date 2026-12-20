"""Own incremental XXH64, fixed public seed zero, without I/O or dependencies.

Facts: Yann Collet's XXH64 specification v0.2.0, xxHash commit
d9dfb8203cd67c576f1d46965ef5c0e48582196d/doc/xxhash_spec.md (its own
permissive document notice checked; library BSD-2-Clause checked separately).
No upstream implementation is incorporated. This module uses the plugin's
own MIT license. Digest bytes use the specification's canonical big endian;
LUCA's separately qualified table serializes intdigest() as little endian.
"""
import struct

__all__ = ['XXH64', 'xxh64']

_MASK = (1 << 64) - 1
_P1, _P2 = 0x9e3779b185ebca87, 0xc2b2ae3d27d4eb4f
_P3, _P4, _P5 = 0x165667b19e3779f9, 0x85ebca77c2b2ae63, 0x27d4eb2f165667c5


def _rotate(value, count):
    value &= _MASK
    return ((value << count) | (value >> (64 - count))) & _MASK


def _round(value, lane):
    return (_rotate(value + lane * _P2, 31) * _P1) & _MASK


class XXH64:
    """Incremental XXH64 seed=0; retains at most 31 input bytes between calls.

    update accepts contiguous binary buffers and returns self. intdigest,
    digest and hexdigest do not finalize/mutate the state; later updates work.
    Non-contiguous or nonbinary buffers raise TypeError before changing state.
    Cancellation and bounded stream reads belong to the calling codec.
    """
    __slots__ = ('_length', '_tail', '_a', '_b', '_c', '_d')

    def __init__(self):
        self._length, self._tail = 0, b''
        self._a, self._b, self._c, self._d = (_P1 + _P2) & _MASK, _P2, 0, (-_P1) & _MASK

    def _stripes(self, data):
        a, b, c, d = self._a, self._b, self._c, self._d
        for first, second, third, fourth in struct.iter_unpack('<4Q', data):
            # Unroll the four fixed lanes to avoid allocating a per-stripe
            # list or retaining caller data during a large streaming update.
            lane = (a + first * _P2) & _MASK
            a = (((lane << 31) | (lane >> 33)) * _P1) & _MASK
            lane = (b + second * _P2) & _MASK
            b = (((lane << 31) | (lane >> 33)) * _P1) & _MASK
            lane = (c + third * _P2) & _MASK
            c = (((lane << 31) | (lane >> 33)) * _P1) & _MASK
            lane = (d + fourth * _P2) & _MASK
            d = (((lane << 31) | (lane >> 33)) * _P1) & _MASK
        self._a, self._b, self._c, self._d = a, b, c, d

    def update(self, raw):
        try:
            view = memoryview(raw).cast('B')
        except (TypeError, ValueError) as error:
            raise TypeError('XXH64 requires a contiguous binary buffer') from error
        self._length += len(view)
        if self._tail:
            needed = 32 - len(self._tail)
            if len(view) < needed:
                self._tail += bytes(view)
                return self
            self._stripes(self._tail + bytes(view[:needed]))
            self._tail, view = b'', view[needed:]
        complete = len(view) // 32 * 32
        if complete:
            self._stripes(view[:complete])
        self._tail = bytes(view[complete:])
        return self

    def intdigest(self):
        if self._length >= 32:
            value = (_rotate(self._a, 1) + _rotate(self._b, 7)
                     + _rotate(self._c, 12) + _rotate(self._d, 18)) & _MASK
            for accumulator in (self._a, self._b, self._c, self._d):
                value = ((value ^ _round(0, accumulator)) * _P1 + _P4) & _MASK
        else:
            value = _P5
        value = (value + self._length) & _MASK
        cursor, tail = 0, self._tail
        while cursor + 8 <= len(tail):
            value ^= _round(0, struct.unpack_from('<Q', tail, cursor)[0])
            value = (_rotate(value, 27) * _P1 + _P4) & _MASK
            cursor += 8
        if cursor + 4 <= len(tail):
            value ^= (struct.unpack_from('<I', tail, cursor)[0] * _P1) & _MASK
            value = (_rotate(value, 23) * _P2 + _P3) & _MASK
            cursor += 4
        for octet in tail[cursor:]:
            value ^= (octet * _P5) & _MASK
            value = (_rotate(value, 11) * _P1) & _MASK
        value ^= value >> 33
        value = (value * _P2) & _MASK
        value ^= value >> 29
        value = (value * _P3) & _MASK
        return value ^ (value >> 32)

    def digest(self):
        return self.intdigest().to_bytes(8, 'big')

    def hexdigest(self):
        return self.digest().hex()


def xxh64(raw):
    """Return the standard seed-zero 64-bit integer for a binary buffer."""
    return XXH64().update(raw).intdigest()
