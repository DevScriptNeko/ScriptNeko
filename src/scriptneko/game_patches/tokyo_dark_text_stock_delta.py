# SPDX-License-Identifier: GPL-3.0-only
"""Stock-backed v2 output for the optional Tokyo Dark shared-label recipe."""

from .delta import BLOCK, CHUNK
from .delta_shifted_xor import encode, exact
from .errors import PatchError


PROFILE = ('profile_tokyo_dark_combined:en-windows-three-vp8-and-shared-save-slot-labels','1.9.0')
DATA = 'package.nw/data.js'
XML = 'package.nw/english.xml'
PINS = {
    DATA:'d7f84a1b27a954266a0e8e094cd1adcdfe28dc6448d711e13b7485bd7aaad1a1',
    XML:'f37e0b621070b2502cad57d911478e3a7bd062dda6a7cdd7d7bda18ce718f526',
}
PNG = b'\x89PNG\r\n\x1a\n'
MAX_NATIVE_PNG = 32 * 1024**2


def applies(profile, name, path):
    return ((profile.get('profile_id'),profile.get('version'))in (PROFILE, ('profile_tokyo_dark_combined:en-windows-short-sign-png', '1.10.0'), ('profile_tokyo_dark_combined:en-windows-audited-short-png-previews', '1.11.0')) and name==path
            and (name in PINS or name.startswith('package.nw/') and name.lower().endswith('.png')))


def common_edge(original, target, source_size, output_size, limit, backward, checkpoint):
    found = 0
    while found < limit:
        checkpoint()
        width = min(CHUNK,limit-found)
        before = exact(original,source_size-found-width if backward else found,width)
        after = exact(target,output_size-found-width if backward else found,width)
        if before!=after:
            pairs = zip(reversed(before),reversed(after)) if backward else zip(before,after)
            return found+next(index for index,(left,right) in enumerate(pairs) if left!=right)
        found += width
    return found


def write(original, target, destination, *, name, source, output, checkpoint):
    if name not in PINS and not (name.startswith('package.nw/') and name.lower().endswith('.png')):
        raise PatchError('invalid_outputs')
    if name in PINS and source['sha256']!=PINS[name]:
        raise PatchError('invalid_outputs')
    source_size,output_size = source['size'],output['size']
    # A v2 C/X record always emits at least 64 KiB. The last record can need
    # nearly two blocks and must fit in both the stock and the revised file.
    last_width = output_size if output_size < 2*BLOCK else BLOCK+output_size%BLOCK
    if not (BLOCK <= output_size <= MAX_NATIVE_PNG and last_width <= source_size <= MAX_NATIVE_PNG):
        raise PatchError('invalid_outputs')
    if name not in PINS and (exact(original,0,len(PNG))!=PNG or exact(target,0,len(PNG))!=PNG):
        raise PatchError('invalid_outputs')
    checkpoint = checkpoint or (lambda: None)
    span = min(source_size,output_size)
    prefix = common_edge(original,target,source_size,output_size,span,False,checkpoint)
    suffix = common_edge(original,target,source_size,output_size,span-prefix,True,checkpoint)
    copies = []
    if prefix:
        copies.append((0,0,prefix))
    if suffix:
        copies.append((source_size-suffix,output_size-suffix,suffix))
    if not copies:
        raise PatchError('invalid_outputs')
    result = encode(original,target,destination,source_size,output_size,copies,checkpoint)
    if (result['original_sha256'],result['output_sha256'],result['literal_bytes'])!=(source['sha256'],output['sha256'],0):
        raise PatchError('output_changed')
    return result
