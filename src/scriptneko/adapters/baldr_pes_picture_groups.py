# SPDX-License-Identifier: GPL-3.0-only
"""Validate picture headers within a pinned MPEG-1 video packet range."""
import re

from scriptneko.game_assets.contracts import GameAssetError


START_CODE = re.compile(rb'\x00\x00\x01(.)',re.DOTALL)


def headers(data, first_payload_length):
    pictures = []
    previous_slice = 0
    for marker in START_CODE.finditer(data):
        code = marker[1][0]
        position = marker.start()
        if code==0:
            if (position+4>first_payload_length or position+8>len(data)
                    or (not pictures and position!=0) or (pictures and not previous_slice)):
                raise ValueError('Invalid picture boundary in the original PES payload')
            header = int.from_bytes(data[position+4:position+8],'big')>>3
            if ((header>>16)&7) not in (1,2,3):
                raise ValueError('Invalid native MPEG picture type')
            pictures.append(header)
            previous_slice=0
        elif pictures and 1<=code<=38 and previous_slice<=code:
            previous_slice=code
        else:
            raise ValueError('Unexpected start code in the prepared picture group')
    if not pictures or not previous_slice:
        raise ValueError('Prepared PES block has an incomplete picture')
    return pictures


def verify_group(stock, prepared, first_payload_length):
    try:
        if headers(stock,first_payload_length)!=headers(prepared,first_payload_length):
            raise ValueError('Prepared picture group changed its original timing, type or order')
    except ValueError as error:
        raise GameAssetError('invalid',str(error)) from error
