# SPDX-License-Identifier: GPL-3.0-only
"""Use the existing C/X package dialect for exact Making*Lovers ARC20 stock."""

from fnmatch import fnmatchcase
import json
from pathlib import Path

from scriptneko.game_patches import arc20_stock_delta
from scriptneko.game_patches.delta import ALGORITHM
from scriptneko.game_patches.delta_shifted_xor import exact
from scriptneko.game_patches.errors import PatchError
from scriptneko.sdk import FormatError, GameAssetError


PROFILE = ('profile_making_lovers_localization:windows-steam-1200720-native-confirmation-ui-v1','1.8.0')
SOURCE = 'sysprg.arc'
STOCK = json.loads(Path(__file__).with_name('making_confirmation_stock_scope.json').read_bytes())


SELECTOR_STOCK = STOCK | {'Archive/data01200.arc': {'size': 7895, 'sha256': 'f25a776e0dcb51f72843eb1e4c76a13bf9537d6aad49a1c97278007102b988e0', 'signature': '44534320464f524d415420312e303000', 'rules': [['selecth', []]]}}

def validate_plan(profile, plan):
    if (profile.get('profile_id'),profile.get('version')) not in (PROFILE, ('profile_making_lovers_localization:windows-steam-1200720-paired-glyphs-v1', '1.9.0')):
        return False
    files = plan['files']
    if not files or len(files) != len({row['name'] for row in files}):
        raise PatchError('source_changed')
    for row in files:
        baseline = (STOCK if profile['version'] == PROFILE[1] else SELECTOR_STOCK).get(row['name'])
        if (row['name'] != row['path'] or baseline is None
                or row['size'] != baseline['size'] or row['sha256'] != baseline['sha256']):
            raise PatchError('source_changed')
    return True


def write(item, original, target, sink, checkpoint, progress):
    name = item['name']
    if name == 'Archive/data01200.arc':
        return selector_change(item, original, target, sink, checkpoint, progress)
    scope = SELECTOR_STOCK.get(name)
    if scope is None or name != item['path'] or item['payload']['algorithm'] != ALGORITHM:
        raise PatchError('invalid_outputs')
    before = {key:scope[key] for key in ('size','sha256')}
    if item['original'] != before:
        raise PatchError('source_changed')
    if not scope['signature'] or not scope['rules']:
        raise PatchError('invalid_outputs')
    signature = bytes.fromhex(scope['signature'])

    def member_allowed(_ordinal, raw):
        try:
            member = raw.split(b'\0',1)[0].decode('cp932')
        except UnicodeError:
            return False
        return any(fnmatchcase(member,pattern) and not any(fnmatchcase(member,skip) for skip in excludes)
                   for pattern,excludes in scope['rules'])

    def verify_member(source, replacement, _ordinal, start, size, after, end_size):
        width = len(signature)
        if (min(size,end_size) < width or exact(source,start,width) != signature
                or exact(replacement,after,width) != signature):
            raise PatchError('invalid_outputs')
        if name == SOURCE:
            from plugins.vn_bgi.making_confirmation_format import verify_native_change

            if max(size,end_size) > 32768:
                raise PatchError('invalid_outputs')
            try:
                verified = verify_native_change(exact(source,start,size),exact(replacement,after,end_size))
            except (FormatError,GameAssetError) as error:
                raise PatchError('invalid_outputs') from error
            if not verified:
                raise PatchError('invalid_outputs')
        return width

    return arc20_stock_delta.write(original,target,sink,original_size=before['size'],
        output_size=item['output']['size'],stock_sha256=before['sha256'],allowed_member=member_allowed,
        unchanged_prefix=verify_member,checkpoint=checkpoint or (lambda:None),progress=progress)


SELECTOR = 'Archive/data01200.arc'


def selector_change(item, original, target, sink, checkpoint, progress):
    from . import fureraba_static_delta, short_resize_stock_delta

    scope = SELECTOR_STOCK[SELECTOR]
    before, after = item['original'], item['output']
    if (item['path'] != SELECTOR or before != {key: scope[key] for key in ('sha256', 'size')}):
        raise PatchError('source_changed')
    if (item['payload']['algorithm'] != short_resize_stock_delta.ALGORITHM
            or not short_resize_stock_delta.valid_sizes(before['size'], after['size'])
            or after['size'] <= before['size']):
        raise PatchError('invalid_outputs')
    # ARC20 with a single changed directory record and a single append.
    witness = dict(scope, codec='vn_bgi:arc20-dsc1')
    proof = fureraba_static_delta.short_payload(original, target, sink, before, after,
                                                witness, checkpoint or (lambda: None))
    if progress:
        progress(after['size'])
    return proof
