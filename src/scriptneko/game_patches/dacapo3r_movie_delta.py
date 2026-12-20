# SPDX-License-Identifier: GPL-3.0-only
"""Keep prepared Da Capo III R patches dependent on the recipient's stock movie."""

from scriptneko.game_patches.delta_fixed_ranges import encode
from scriptneko.game_patches.errors import PatchError

from scriptneko.adapters.game_patch_dacapo3r_movies import PATH, PREPARED_PROFILES, catalogue
from . import delta_shifted_xor


def applies(profile, name, path):
    identity = profile.get('profile_id'), profile.get('version')
    if identity not in PREPARED_PROFILES or not name.startswith(PATH+'/'):
        return False
    if name != path or name.removeprefix(PATH+'/') not in catalogue(identity):
        raise PatchError('invalid_outputs')
    return True


def write(original, target, output, *, profile, name, original_size, output_size, checkpoint, shifted_stock_extents=None):
    identity = profile.get('profile_id'), profile.get('version')
    rule = catalogue(identity)[name.removeprefix(PATH+'/')]
    if original_size != rule['size']:
        raise PatchError('invalid_outputs')
    if rule.get('shifted_copy'):
        if not shifted_stock_extents or not original_size <= output_size <= rule['max_size']:
            raise PatchError('invalid_outputs')
        proof = delta_shifted_xor.encode(original, target, output, original_size, output_size,
                                         shifted_stock_extents, checkpoint or (lambda: None))
    else:
        if shifted_stock_extents is not None or original_size != output_size:
            raise PatchError('invalid_outputs')
        proof = encode(original, target, output, original_size, rule['ranges'], checkpoint)
    if proof['original_sha256'] != rule['source_sha256']:
        raise PatchError('source_changed')
    return proof
