# SPDX-License-Identifier: GPL-3.0-only
"""Encode a qualified Tokyo Dark WebM using the existing installer stock delta."""

from scriptneko.adapters.tokyo_dark_old_webm import IDS, catalogue

from .delta_shifted_xor import encode
from .errors import PatchError


def applies(profile, name, destination):
    if (profile.get('profile_id'), profile.get('version')) not in IDS or name != destination:
        return False
    return any(rule['destination'] == name for rule in catalogue().values())


def write(original, target, wire, *, name, source, output, copies, checkpoint=None):
    rule, = [item for item in catalogue().values() if item['destination'] == name]
    if ((source['size'], source['sha256']) != (rule['stock_bytes'], rule['sha256'])
            or not 0 < output['size'] <= source['size'] + rule['prepared_bytes_limit'] or not copies):
        raise PatchError('invalid_outputs')
    result = encode(original, target, wire, source['size'], output['size'], copies, checkpoint or (lambda: None))
    if (result['original_sha256'], result['output_sha256'], result['literal_bytes']) != (
            source['sha256'], output['sha256'], 0):
        raise PatchError('output_changed')
    return result

