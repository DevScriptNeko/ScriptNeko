# SPDX-License-Identifier: GPL-3.0-only
"""Use stock-relative commands for the exact bounded fixed UI carrier."""

from hashlib import sha256

from plugins.resource_musicus_direct_ui.direct_ui import FIELDS, MusicusDirectUseArchive
from plugins.vn_yox_plain.voice_settings import OFFSET, SLOT_SIZE, SOURCE_SIZE
from .delta import ALGORITHM
from .delta_shifted_xor import encode, exact
from .errors import PatchError


PROFILE = ('profile_musicus_localization:windows-steam-1418180-yox-en-direct-use-labels','1.8.0')
CAST_DISPLAY_PROFILE = ('profile_musicus_localization:windows-steam-1418180-yox-en-cast-display-names', '1.9.0')
NARRATED_PROFILE = ('profile_musicus_localization:windows-steam-1418180-yox-en-narrated-roles', '1.10.0')
CARRIER = 'base/config_en.dat'
SOURCE_SHA256 = '095b49c9ce9516c595180b5b32f28d4cfab8ea725b425aca75f272de075d46ad'


def applies(profile, name, path):
    return ((profile.get('profile_id'), profile.get('version')) in (PROFILE, CAST_DISPLAY_PROFILE, NARRATED_PROFILE)
            and name == path == CARRIER)


def unchanged_spans():
    cursor = 0
    for _, offset, _ in FIELDS:
        at = OFFSET + offset
        if at > cursor:
            yield (cursor,cursor,at-cursor)
        cursor = at + SLOT_SIZE
    yield (cursor,cursor,SOURCE_SIZE-cursor)


def write(row, stock, output, wire, checkpoint, progress):
    if (row['name'] != CARRIER or row['path'] != CARRIER or row['payload']['algorithm'] != ALGORITHM
            or row['original'] != {'size':SOURCE_SIZE,'sha256':SOURCE_SHA256}
            or row['output']['size'] != SOURCE_SIZE):
        raise PatchError('invalid_outputs')
    check = checkpoint or (lambda:None)
    check()
    if sha256(exact(stock,0,SOURCE_SIZE)).hexdigest() != SOURCE_SHA256:
        raise PatchError('source_changed')
    archive = MusicusDirectUseArchive(check)
    archive.inspect(stock,archive.config)
    archive.inspect(output,archive.config)
    result = encode(stock,output,wire,SOURCE_SIZE,SOURCE_SIZE,tuple(unchanged_spans()),check)
    if (result['original_sha256'],result['output_sha256'],result['literal_bytes']) != (
            SOURCE_SHA256,row['output']['sha256'],0):
        raise PatchError('output_changed')
    if progress:
        progress(SOURCE_SIZE)
    return result
