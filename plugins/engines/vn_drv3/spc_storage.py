# SPDX-License-Identifier: GPL-3.0-only
"""Bounded decoding of the clear Danganronpa V3 PC SPC storage modes."""

MAX_ENTRY_BYTES = 256 * 1024**2


def unpack(payload: bytes, mode: int, expected: int) -> bytes:
    if type(expected) is not int or not 0 <= expected <= MAX_ENTRY_BYTES:
        raise ValueError('SPC expanded size is outside the supported range')
    if type(payload) is not bytes or len(payload) > MAX_ENTRY_BYTES:
        raise ValueError('SPC stored data is outside the supported range')
    if mode == 1:
        if len(payload) != expected:
            raise ValueError('SPC raw entry length differs from its declaration')
        return payload
    if mode != 2:
        raise ValueError('Unsupported SPC storage mode')

    if len(payload) >= 1024**2:
        try:
            from .spc_accel import unpack_mode2
            return unpack_mode2(payload, expected)
        except ImportError:
            pass
    return unpack_mode2_python(payload, expected)


def unpack_mode2_python(payload, expected):
    output = bytearray()
    cursor = 0
    while cursor < len(payload):
        control = payload[cursor]
        cursor += 1
        if cursor == len(payload) and len(output) != expected:
            raise ValueError('SPC control byte has no tokens')
        for bit in (128, 64, 32, 16, 8, 4, 2, 1):
            if cursor == len(payload):
                break
            if control & bit:
                if len(output) == expected:
                    raise ValueError('SPC literal exceeds declared output length')
                output.append(payload[cursor])
                cursor += 1
                continue
            if len(payload) - cursor < 2:
                raise ValueError('SPC reference is truncated')
            token = payload[cursor] | (payload[cursor + 1] << 8)
            cursor += 2
            length = (token >> 10) + 2
            distance = 1024 - (token & 1023)
            if distance > len(output) or len(output) + length > expected:
                raise ValueError('SPC reference exceeds the decoded window or output length')
            start = len(output) - distance
            seed = output[start:start + min(length, distance)]
            output.extend((seed * ((length + len(seed) - 1) // len(seed)))[:length])
    if len(output) != expected:
        raise ValueError('SPC decoded length differs from its declaration')
    return bytes(output)
