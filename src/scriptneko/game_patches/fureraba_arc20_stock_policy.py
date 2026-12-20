# SPDX-License-Identifier: GPL-3.0-only
"""Keep Fureraba story and graphic changes relative to verified stock archives."""

from fnmatch import fnmatchcase

from .arc20_stock_delta import write
from .delta_shifted_xor import exact
from .errors import PatchError


PROFILE = ('profile_fureraba_localization:windows-steam-822760-bold-header-and-line-feed','1.5.0')


def applies(profile,name,path):
    if (profile.get('profile_id'),profile.get('version'))!=PROFILE:
        return False
    if name!=path or name not in STOCK:
        raise PatchError('invalid_outputs')
    return True


def encode(original,target,output,name,original_info,output_info,checkpoint,progress):
    size,pin,signature,rules = STOCK[name]
    if original_info!={'size':size,'sha256':pin}:
        raise PatchError('source_changed')

    def allowed(_ordinal,raw):
        try:
            member = raw.split(b'\0',1)[0].decode('cp932',errors='strict')
        except UnicodeDecodeError:
            return False
        return any(fnmatchcase(member,pattern) and not any(fnmatchcase(member,skip) for skip in excludes)
                   for pattern,excludes in rules)

    def prefix(source,replacement,_ordinal,old_at,old_size,new_at,new_size):
        if min(old_size,new_size)<len(signature) or exact(source,old_at,len(signature))!=signature:
            raise PatchError('invalid_outputs')
        if exact(replacement,new_at,len(signature))!=signature:
            raise PatchError('output_changed')
        return len(signature)

    return write(original,target,output,original_size=size,output_size=output_info['size'],stock_sha256=pin,
                 allowed_member=allowed,unchanged_prefix=prefix,checkpoint=checkpoint,progress=progress)


STOCK = {
    'Archive/data01800.arc': (332339, 'e0dbe9f36b05b2b70c0cb3061bd86b177688ee16028c8b0974fac4c1f9dbf4df', b'DSC FORMAT 1.00\x00', (('a*', ()), ('b*', ()), ('c*', ()))),
    'Archive/data01810.arc': (848027, '889da05fc7b029bfdbb359057c0685a7ef22ece071503fb199fdd98eea8be0d3', b'DSC FORMAT 1.00\x00', (('h*', ()), ('m*', ()), ('r*', ()), ('y*', ()))),
    'Archive/data01860.arc': (527620, '1f8d1cc616231f30e937aeeefe427147d0fe57ac63fa031bd6566b979230bd08', b'DSC FORMAT 1.00\x00', (('a*', ()), ('b*', ()), ('c*', ()), ('d*', ()), ('r*', ()))),
    'Archive/data01870.arc': (526803, '6d25ed987e4ff93b9b213f37fa749e428360cea190d76fc3c9bac07060839a84', b'DSC FORMAT 1.00\x00', (('a*', ()), ('b*', ()), ('c*', ()), ('d*', ()), ('r*', ()))),
    'Archive/data01880.arc': (520689, '5344fb195140d9c4ce34b2f22d8122f4ea14150a7e54f9d481d10357dc509005', b'DSC FORMAT 1.00\x00', (('a*', ()), ('b*', ()), ('c*', ()), ('d*', ()), ('r*', ('r_yuzuyu_01',)), ('r_yuzuyu_01', ()))),
    'Archive/data01890.arc': (462554, 'c9f54e220198cd2ce04e2ed9702d7e4050557406998cc63ee29b44b2f6f5e3a8', b'DSC FORMAT 1.00\x00', (('a*', ()), ('b*', ()), ('c*', ()), ('d*', ()), ('r*', ('r_misaki_02',)), ('r_misaki_02', ()))),
    'Archive/data02000.arc': (356324356, '57c5ff181b2f8b69e1cce204385d4c3d8d8b4ada151f59b3317a7d89c8c0d204', b'CompressedBG___\x00', (('*', ()),)),
    'Archive/data02020.arc': (16079941, 'de3c472404c261b60e276bb253bd6269e8a318f6e5f5ed6e9de2481340cb3afb', b'CompressedBG___\x00', (('*', ()),)),
    'Archive/data02100.arc': (1014596981, '6b943e084afd926358494d322c9e0772c29b118ea2069124d9f2ac042c254c64', b'CompressedBG___\x00', (('*', ()),)),
    'Archive/data02200.arc': (433914350, 'fbd583857e81e91b740286d1064f9446322c6bb893abc178b129c4f33a0514b4', b'CompressedBG___\x00', (('*', ()),)),
    'Archive/data02210.arc': (7688478, '3a9152153849846d1ed64d9235222206162ff5591bcb6e4c272b09a4d423731a', b'CompressedBG___\x00', (('*', ()),)),
    'Archive/data02300.arc': (8295691, '83234c8fec658c7050acc489448b2f91374279d3ace95d5863c53ab8491a5c8d', b'CompressedBG___\x00', (('*', ()),)),
    'Archive/data02400.arc': (1173697, '2867534de5c8461266aa1952d068938ebf9db95de3c8fc073a92130082f6b58d', b'CompressedBG___\x00', (('*', ()),)),
    'Archive/data02600.arc': (18875370, '45503a5cd779f854548a034da47f91668ff8c85fa4dbe635133868c9c047ecee', b'CompressedBG___\x00', (('*', ()),)),
    'Archive/data02700.arc': (4033873, 'c0e9af596cdc8579503000b8d269fc232fe785b8cc521986afddd6730d7fad3f', b'CompressedBG___\x00', (('*', ()),)),
    'Archive/data02800.arc': (2019468, 'e5d49f4d15a6e8f9117120e6de9bedda118a0e3370c188223105df3b1ecb9d90', b'CompressedBG___\x00', (('*', ()),)),
    'Archive/data02810.arc': (3221493, '6fed159f4eab04f90f31ccbf03817574371a36f8a09a993c23faecc42eb515aa', b'CompressedBG___\x00', (('*', ()),)),
    'Archive/data02910.arc': (66270619, 'e20a77c946bfb7297b8851204ee386b8e2197461ecfb43b4b8ead645863f0122', b'CompressedBG___\x00', (('fl_roll0*', ()), ('fl_roll_hi', ()), ('fl_roll_mi', ()), ('fl_roll_ri', ()), ('fl_roll_yu', ()))),
    'sysgrp.arc': (22719967, '04c85c20d22d2ddd5f1e505d032b7491fa13c7d8714d269d8da8bfd4f202b62c', b'CompressedBG___\x00', (('*', ()),)),
}
