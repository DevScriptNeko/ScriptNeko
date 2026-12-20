# SPDX-License-Identifier: GPL-3.0-only
"""Bounded, SHA-pinned reviewed format facts; portable across LF/CRLF checkouts."""
from hashlib import sha256
from pathlib import Path
import json

from scriptneko.sdk import GameAssetError

ROOT=Path(__file__).parent
MAX_BYTES=128*1024
DIGESTS={
    'investigations_rgba_scope.json':'634400916496395195c27a892d962a6a26a3047512db676e86ad36eda74b1813',
    'investigations_extended_rgba_scope.json':'86cee74e97510e1576c153eba69c4c18bcd7eef6ed6437d766cca69d72fcff56',
    'investigations_all_assets_scope.json':'bedfe80382b3837e2a2da197c995f6bc0959477dab5a25cd7191cc84f6593a93',
    'investigations_message_widths.json':'e8ba04c7d3bd4051a0c2d897d03c8be8b2b17767161726163af934db714bc649',
    'investigations_first_case_facts.json':'10cab3b7b613a3ec8659ea3286c7bccec19323942d08e4fe222934c2c36b57c7',
    'investigations_legacy_empty.json':'5f83f78d86d9d31d60534a8987c7d975e71ef3ffbcaa73b15eac7109f335c78b',
}


def load(name):
    if type(name) is not str or name not in DIGESTS:
        raise GameAssetError('config','Unknown reviewed Investigations metadata file')
    try:
        with (ROOT/name).open('rb') as stream:raw=stream.read(MAX_BYTES+1)
    except OSError as error:
        raise GameAssetError('config','Reviewed Investigations metadata is unavailable') from error
    if len(raw)>MAX_BYTES or sha256(raw.replace(b'\r\n',b'\n')).hexdigest()!=DIGESTS[name]:
        raise GameAssetError('config','Reviewed Investigations metadata differs from its qualified fingerprint')
    return json.loads(raw)
