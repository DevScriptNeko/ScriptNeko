# SPDX-License-Identifier: GPL-3.0-only
"""Build stock-dependent v2 transport for only the exact compact Mermaid carriers."""
from . import delta_shifted_xor
from .errors import PatchError


PROFILE = ('profile_mermaid_native:en-native-v6-compact-stock', '1.6.0')


def applies(profile):
    return (profile.get('profile_id'), profile.get('version')) == PROFILE


def write(original, target, output, item, checkpoint, progress, *, language='en'):
    from plugins.vn_unity_container.mermaid_compact_en import SOURCES, MAX_OUTPUT, copy_spans
    from scriptneko.sdk import GameAssetError

    name = item['name']
    before, after = item['original'], item['output']
    if name != item['path'] or name not in SOURCES or (before['size'], before['sha256']) != SOURCES[name]:
        raise PatchError('invalid_outputs')
    if not 64 * 1024 <= after['size'] <= MAX_OUTPUT:
        raise PatchError('invalid_outputs')
    try:
        copies = copy_spans(name, original, target, language=language)
    except GameAssetError as error:
        raise PatchError('output_changed') from error
    result = delta_shifted_xor.encode(original, target, output, before['size'], after['size'],
                                      copies, checkpoint or (lambda: None))
    if result['literal_bytes'] or result['original_sha256'] != before['sha256'] or result['output_sha256'] != after['sha256']:
        raise PatchError('output_changed')
    if progress:
        progress(after['size'])
    return result
