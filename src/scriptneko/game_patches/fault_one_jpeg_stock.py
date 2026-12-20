# SPDX-License-Identifier: GPL-3.0-only
"""Write compact stock-relative installer deltas for the Fault One 1.10 option."""

import re

from scriptneko.game_assets.profile_ids import canonical_profile_id
from scriptneko.game_patches.delta_shifted_xor import encode,exact
from scriptneko.game_patches.errors import PatchError


PROFILE = ('profile_fault_one_english_percent:steam-windows-en-native-lossless-jpeg-slots','1.10.0')
STOCK = {
    'game/9i.rpa': (137609340,'34cf8d06f3e1c67d186b2e19d58990291fd92b6eb273042f51e1ec99754a8070'),
    'game/aero.rpa': (73732068,'8fb5dfa1cd7dc163326eaf7aa48a4f31ffee7f645dc06b49b98b8571350262d2'),
    'game/aero2.rpa': (4449287,'e8c8c1f75ca62798a59d20312bd5d1d69fcde0d828de28d36d1c75d255d825b6'),
    'game/archive.rpa': (552902115,'e7ba8b055cb125fea71eab9472e9870fcc8eb00e8e09d19faeb172b8d3cbfa88'),
    'game/archive2.rpa': (62902224,'85e86be635b0516a91a351d01be910fc395a35627b5d556a7fd3863df315f92f'),
}
HEADER = re.compile(rb'RPA-3\.0 ([0-9a-f]{16}) ([0-9a-f]{8})\n')
HEADER_SIZE = 34


FAULT_TWO_PROFILE = ('profile_fault_milestone_two_graphics:steam-windows-en-lossless-jpeg-gallery-and-clerk-v8', '1.10.0')
FAULT_TWO_STOCK = {
    'game/9i.rpa': (96355603, '5bffb3ca2621a2b4965f00e2232c28e3a33707244fa7e0e8340879a878c95efc'),
    'game/archive.rpa': (1343584754, 'e63f5b352b39b816b8cae6318ec7a4e5c9a7f6ca0706dcaa126689ed908b9c2b'),
    'game/archive2.rpa': (119627291, 'b76135dd4c19119cb9d6b9f8ab831ad920d953b3938cf50f7d8670f079dfa660'),
    'game/aero.rpa': (98542004, '06a6cb2387e3d2629cac6913f641ce2948916dbb2586aa6fdb842f6e3901de44'),
    'game/aero2.rpa': (4313586, '0cf49993cb57a70114f9d9ca35118f1a91829f3d78cf81bbe0f8794572d8a40c'),
}

def matches(profile,item):
    identity = (canonical_profile_id(profile.get('profile_id')), profile.get('version'))
    if identity in (FAULT_TWO_PROFILE, ('profile_fault_milestone_two_graphics:steam-windows-en-native-window-caption-v9', '1.11.0')):
        expected = FAULT_TWO_STOCK.get(item['name'])
    elif identity in (PROFILE, ('profile_fault_one_english_percent:steam-windows-en-lossless-jpeg-and-credits-thanks', '1.11.0')):
        expected = STOCK.get(item['name'])
    else:
        return False
    if expected is None:
        return False
    if (item['original']['size'], item['original']['sha256']) != expected:
        raise PatchError('source_changed')
    return True


def write(item,original,target,output,checkpoint,progress):
    name = item['name']
    prior = item['original']
    stock_identity = (prior['size'], prior['sha256'])
    if name != item['path'] or stock_identity not in (STOCK.get(name), FAULT_TWO_STOCK.get(name)):
        raise PatchError('source_changed')
    size, pin = stock_identity
    changed = item['output']['size']
    before = HEADER.fullmatch(exact(original,0,HEADER_SIZE))
    after = HEADER.fullmatch(exact(target,0,HEADER_SIZE))
    if (before is None or after is None or before[2]!=after[2]
            or not HEADER_SIZE<=int(before[1],16)<size<=int(after[1],16)<changed):
        raise PatchError('output_changed')
    ranges = ((HEADER_SIZE,HEADER_SIZE,size-HEADER_SIZE),)
    result = encode(original,target,output,size,changed,ranges,checkpoint or (lambda: None))
    if result['original_sha256']!=pin:
        raise PatchError('source_changed')
    if result['output_sha256']!=item['output']['sha256'] or result['literal_bytes']!=0:
        raise PatchError('output_changed')
    progress(changed)
    return result
