# SPDX-License-Identifier: GPL-3.0-only
"""Exact To the Moon Polish-slot ZIP writer that preserves unmodified records."""
from collections.abc import Mapping
from hashlib import sha256

from scriptneko.sdk import ArchiveIndex

from . import raw_zip
from .zip_locale import (
    MAX_EXPANDED, MAX_MEMBER, MAX_SOURCE, MoonLocaleZip, alias, archive, body,
    bounded_bytes, emit, fail,
)


CODEC = 'vn_moon_locale:language-zip-stock-polish'
VARIANT = 'moon-lang-zip-stock-polish-v1'
STOCK = 'cf13fb13da0d6b16777d5a514f2518e56ef0d9f5ce4590a2b12d3d860edac584'
SIZE = 17209465
DIALOGUE = 'lang/pl/lang.rxdata'


def admitted(name):
    return name == DIALOGUE or name.startswith('lang/pl/') and name.endswith('.png')


class CompactPolishZip(MoonLocaleZip):
    codec_id = CODEC

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the exact unencrypted Polish language ZIP variant')

    def index(self, raw):
        raw_zip.layout(raw)
        native = super().index(raw)
        return ArchiveIndex(CODEC, native.members, native.state)

    def rebuild(self, source, index, replacements, output, config):
        stock, registered = self.checked(source, index, config)
        if len(stock) != SIZE or sha256(stock).hexdigest() != STOCK:
            fail('edition', 'The original To the Moon lang.dat fingerprint differs')
        if alias(source, output) or not isinstance(replacements, Mapping):
            fail('stream', 'Localization rebuild requires distinct source and output')
        changes = {}
        measured = 0
        with archive(stock) as (original, _):
            for key, stream in replacements.items():
                if type(key) is not str or alias(source, stream) or alias(output, stream):
                    fail('stream', 'Invalid localization replacement or alias')
                member = registered.member(key)
                if not admitted(member.name):
                    fail('variant', 'Only stock Polish dialogue and PNG entries may change')
                value = bounded_bytes(stream, MAX_MEMBER)
                measured += len(value)
                if measured > MAX_EXPANDED:
                    fail('limit', 'Localization replacements exceed their aggregate budget')
                if value != body(original, original.getinfo(member.name)):
                    changes[member.name] = value
        result = raw_zip.rebuild(stock, changes)
        if bounded_bytes(source, MAX_SOURCE) != stock:
            fail('conflict', 'Localization ZIP changed during rebuild')
        with archive(result) as (reopened, _):
            if any(body(reopened, reopened.getinfo(name)) != value for name, value in changes.items()):
                fail('integrity', 'Localization ZIP changed the replacement content')
        emit(output, result)
