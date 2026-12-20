# SPDX-License-Identifier: GPL-3.0-only
"""Admit stock-relative transport for the qualified CHAOS;CHILD Steam recipe."""
from pathlib import PurePosixPath

from scriptneko.game_patches.errors import PatchError

from .chaos_child_stock_delta import write_delta


PROFILE = ('profile_chaos_child_steam:windows-steam-970570-3832581-en-paired', '1.1.0')
STOCK = {
    'USRDIR/bg1.mpk': (1360361130, '032d408b486342b498464e8343ec8dc2a0cfd5d99f520eeb3ce529b6e0bbfebc', {'.png', '.dds'}),
    'USRDIR/bg2.mpk': (795151978, '9ffcefb562558d596c060a875c91a413a95c1892901cb412f8687051697ca987', {'.png'}),
    'USRDIR/bgeffect.mpk': (72554077, '79eeab859e64e0008e96ea226c5446afad510d01c3ac141de6adad5d81bdf0d0', {'.png'}),
    'USRDIR/chara.mpk': (873017865, 'c4fab7a7c2e49e21db6d197997339d4d210bae4716504d51d78e30df44347f22', {'.png', '.lay'}),
    'USRDIR/manual.mpk': (4150400, '388fc2a54e3a5e8653d69577701ca6386f6bb627cb04f1091fb8097c8fcd3f29', {'.dds'}),
    'USRDIR/mask.mpk': (2069283, 'b2962b7b8520ec3e752ad1d7d7bc1a07363ee80dfb47a2cda3bdd23f1128980a', {'.png'}),
    'USRDIR/script.mpk': (8376340, '54b29d4a048d6bd8fdc82dee15f443eb6977b72a2a10da79ef4837f991ba6052', {'.scx'}),
    'USRDIR/system.mpk': (180035036, '661b2fbb8c12a72a246ac7636672ca6256174b608fca529b9945a3d5480564f5', {'.dds'}),
}


def applies(profile, item):
    if (profile.get('profile_id'), profile.get('version')) != PROFILE:
        return False
    name = item['name']
    if name not in STOCK or name != item['path']:
        raise PatchError('invalid_outputs')
    size, digest, _ = STOCK[name]
    if item['original'] != {'size': size, 'sha256': digest}:
        raise PatchError('source_changed')
    return True


def write(stock, target, output, item, checkpoint, progress):
    name = item['name']
    allowed_suffixes = STOCK[name][2]

    def admitted(member):
        suffix = PurePosixPath(member).suffix.lower()
        if suffix not in allowed_suffixes:
            return False
        return suffix != '.lay' or member.lower().endswith('_.lay')

    result = write_delta(stock, target, output, admitted=admitted,
                         original_sha256=item['original']['sha256'],
                         output_sha256=item['output']['sha256'], checkpoint=checkpoint)
    progress(item['output']['size'])
    return result
