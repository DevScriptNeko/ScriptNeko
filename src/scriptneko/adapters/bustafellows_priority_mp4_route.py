# SPDX-License-Identifier: GPL-3.0-only
"""Bind a prepared MP4 sidecar to the exact captured BUSTAFELLOWS recipe."""

import json
from pathlib import Path

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from .bustafellows_priority_mp4_guard import validate_sidecar


PROFILE = ('profile_bustafellows_localization:windows-1494470-en-priority-mp4-v7', '1.7.0')
NAME = 'BUSTAFELLOWS_Data/sharedassets0.resource'
STOCK = (112904760, '17bd9e751f13d92da1e78e3be32ea25243dc15ba45be93ebfa34181a0f466129')
CODEC = 'vn_unity_container:loose'


def authorize(profile, declaration):
    identity = (profile['profile_id'], profile['version']) if profile else None
    if identity != PROFILE or declaration != CODEC:
        raise GameAssetError('lineage', 'Prepared BUSTAFELLOWS MP4s require the exact frozen caption recipe')


def accept(original, upload, candidate, checkpoint):
    size, checksum = STOCK
    with (open_readonly(original.parent, original.name, prevent_changes=True, writable_parents=True) as before,
          open_readonly(upload.parent, upload.name, prevent_changes=True, writable_parents=True) as after):
        if hash_stream(after, size, checkpoint=checkpoint) != {key: candidate[key] for key in ('size', 'sha256')}:
            raise GameAssetError('upload_changed', 'The prepared BUSTAFELLOWS MP4 sidecar changed after upload')
        table = json.loads(Path(__file__).with_name('bustafellows_priority_mp4_clips.json').read_bytes())
        try:
            spans, _ = validate_sidecar(before, after, table, checksum, checkpoint)
        except ValueError as error:
            raise GameAssetError('invalid', f'Invalid BUSTAFELLOWS MP4 sidecar. {error}') from error
    merged = []
    for source, target, length in spans:
        if merged:
            previous_source, previous_target, previous_length = merged[-1]
            if source == previous_source+previous_length and target == previous_target+previous_length:
                merged[-1] = previous_source, previous_target, previous_length+length
                continue
        merged.append((source, target, length))
    return tuple(merged)
