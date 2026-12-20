# SPDX-License-Identifier: GPL-3.0-only
from hashlib import sha256
from pathlib import Path
import json

from scriptneko.sdk import profile_from_dict
from .mixed_crm_archive import MixedCrmArchive
from .compact_base import CompactSharedBaseArchive as SharedBaseArchive


def setup(context):
    with Path(__file__).with_name('profile.json').open('rb') as stream:
        raw = stream.read(2 * 1024**2 + 1)
    if sha256(raw).hexdigest() != '0c606fddf72e2f39578ebc2f10bfccb5b1b724d8555e8662069f0d8081dbc383':
        raise ValueError('The Dal Segno shared base recipe differs from the qualified scope')
    host = context.host
    check = (lambda: host.invocation.cancellation.check()) if host is not None else (lambda: None)
    context.register_archive_codec(SharedBaseArchive(check))
    context.register_game_profile(profile_from_dict(json.loads(raw)))

    raw = Path(__file__).with_name('paired-profile.json').read_bytes()
    if sha256(raw).hexdigest() != 'e28c3e942efb5722b9a81bf8c58988058526e0d31079c1628799ae4390c4b231':
        raise ValueError('Private Dal Segno scope drifted')
    context.register_game_profile(profile_from_dict(json.loads(raw)))

    with Path(__file__).with_name('title-profile.json').open('rb') as stream:
        raw = stream.read(2 * 1024**2 + 1)
    if sha256(raw).hexdigest() != '21bf04223854c89d48fa76cb4ba67ea747301be5dbc6852f55b01cb4bb6c7e42':
        raise ValueError('Dal Segno title-window recipe differs from the qualified source')
    context.register_game_profile(profile_from_dict(json.loads(raw)))

    with Path(__file__).with_name('mixed-profile.json').open('rb') as stream:
        raw = stream.read(2 * 1024**2 + 1)
    if sha256(raw).hexdigest() != '7a57d04360ad4589b856b9575d9c02308a3e056ee4a6b8fa9a972996532d2ba9':
        raise ValueError('Dal Segno unified static recipe differs from the qualified source')
    context.register_archive_codec(MixedCrmArchive(check))
    context.register_game_profile(profile_from_dict(json.loads(raw)))
