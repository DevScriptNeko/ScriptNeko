# SPDX-License-Identifier: GPL-3.0-only
"""Independent reflected CRC-16, derived through stdlib's normal recurrence."""
import binascii


def reflect(value, bits):
    result = 0
    for _ in range(bits):
        result = (result << 1) | (value & 1)
        value >>= 1
    return result


_REVERSE_BYTE = bytes(reflect(value, 8) for value in range(256))


def update(data, state=0xffff):
    return reflect(binascii.crc_hqx(data.translate(_REVERSE_BYTE), reflect(state, 16)), 16)
