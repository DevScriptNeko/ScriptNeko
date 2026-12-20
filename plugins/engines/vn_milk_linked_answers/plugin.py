# SPDX-License-Identifier: GPL-3.0-only
from hashlib import sha256
import json
from pathlib import Path

from scriptneko.sdk import profile_from_dict

from .linked import MilkLinkedAnswers


class CompanionFormat(MilkLinkedAnswers):
    format_id = 'vn_milk_linked_answers:linked-input'


def setup(context):
    with Path(__file__).with_name('profile.json').open('rb') as source:
        raw = source.read(2 * 1024**2 + 1)
    if sha256(raw).hexdigest() != '9c0e47d4cad03c2abcf2d3bebf9e25ef7abfd06d66b80fbdfd90ed505da2201f':
        raise ValueError('Pinned Milk Inside linked-input recipe changed')
    context.register_format(CompanionFormat())
    context.register_game_profile(profile_from_dict(json.loads(raw)))
