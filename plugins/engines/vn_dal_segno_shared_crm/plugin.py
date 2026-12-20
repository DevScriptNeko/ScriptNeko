# SPDX-License-Identifier: GPL-3.0-only
from hashlib import sha256
import json
from pathlib import Path

from scriptneko.sdk import profile_from_dict
from .detach_archive import DetachedOwnerArchive


def setup(context):
    path = Path(__file__).with_name('profile.json')
    with path.open('rb') as stream:
        raw = stream.read(2 * 1024**2 + 1)
    if sha256(raw).hexdigest() != '26933ecd482ee956516edf7d19ad1b91e9feca006e8bcd2c30fd6f9c7043ea86':
        raise ValueError('Pinned Dal Segno companion recipe changed')
    host = context.host
    check = (lambda: host.invocation.cancellation.check()) if host is not None else (lambda: None)
    context.register_archive_codec(DetachedOwnerArchive(check))
    context.register_game_profile(profile_from_dict(json.loads(raw)))
