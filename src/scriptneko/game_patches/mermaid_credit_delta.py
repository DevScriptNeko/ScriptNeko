# SPDX-License-Identifier: GPL-3.0-only
"""Authored credit group headings over one exact stock-relative carrier."""
from . import delta_shifted_xor
from .errors import PatchError


PROFILE = 'profile_mermaid_credit_headings:windows-steam-2701440-'
VERSION = '1.0.0'
LOCALES = {PROFILE + tag: tag for tag in ('en', 'ja')}


def selected(profile, plan, extras):
    locale = LOCALES.get(profile.get('profile_id')) if profile.get('version') == VERSION else None
    if locale is None:
        return None
    from plugins.vn_unity_container.mermaid_credit_headings import LOCALE, SOURCE
    if extras or len(plan['files']) != 1:
        raise PatchError('invalid_outputs')
    item, = plan['files']
    if (item['name'], item['path'], item['size'], item['sha256']) != (LOCALE, LOCALE, *SOURCE):
        raise PatchError('source_changed')
    return locale


def write(item, original, target, output, locale, checkpoint, report):
    from plugins.vn_unity_container.mermaid_credit_headings import MAX_ARCHIVE, canonical_stock_copy
    from scriptneko.sdk import FormatError, GameAssetError
    original_meta, revised = item['original'], item['output']
    if not 65536 <= revised['size'] <= MAX_ARCHIVE:
        raise PatchError('invalid_outputs')
    try:
        copies = canonical_stock_copy(original, target, locale)
    except (FormatError, GameAssetError) as error:
        raise PatchError('output_changed') from error
    result = delta_shifted_xor.encode(original, target, output, original_meta['size'], revised['size'], copies,
                                      checkpoint or (lambda: None))
    if (result['literal_bytes'] or result['original_sha256'] != original_meta['sha256']
            or result['output_sha256'] != revised['sha256']):
        raise PatchError('output_changed')
    if report:
        report(revised['size'])
    return result
