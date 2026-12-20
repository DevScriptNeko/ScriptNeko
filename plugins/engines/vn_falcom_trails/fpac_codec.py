# SPDX-License-Identifier: GPL-3.0-only
"""Bounded ScriptNeko archive codec for the witnessed plain Falcom FPAC layout."""

from collections.abc import Mapping
from contextlib import nullcontext

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from . import wire_fpac as native, plain_fpac_rebuild as output


class PlainFpacArchive:
    api_version = 1
    batch_read_api_version = 1
    can_write = True
    codec_id = 'vn_falcom_trails:plain'
    version = '1.0.0'

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': 'falcom-plain-fpac-v1'}:
            raise GameAssetError('config', 'Select the witnessed plain Falcom FPAC variant')

    def inspect(self, source, config):
        self.validate_config(config)
        extent = source.seek(0, 2)
        source.seek(0)
        try:
            items, _start, pin = native.directory(source, extent)
        except (ValueError, OSError) as error:
            raise GameAssetError('variant', 'The source is outside the witnessed plain FPAC layout') from error
        entries = tuple(ArchiveMember(str(i), row.name, row.length, row.offset) for i, row in enumerate(items))
        return ArchiveIndex(self.codec_id, entries, (extent, pin))

    def checked(self, source, index, config):
        fresh = self.inspect(source, config)
        if fresh != index or fresh.state != index.state:
            raise GameAssetError('conflict', 'FPAC archive directory has changed since inspection')
        return fresh

    def read_member(self, source, index, key, target, config):
        self.read_members(source, index, (key,), lambda _key: nullcontext(target), config)

    def read_members(self, source, index, keys, open_output, config):
        fresh = self.checked(source, index, config)
        if type(keys) is not tuple or len(set(keys)) != len(keys):
            raise GameAssetError('contract', 'FPAC batch requires unique native member keys')
        for key in keys:
            member = fresh.member(key)
            with open_output(key) as target:
                try:
                    output.transfer(source, target, member.state, member.size)
                except (ValueError, OSError) as error:
                    raise GameAssetError('archive', 'Could not stream the complete FPAC member') from error

    def rebuild(self, source, index, replacements, target, config):
        fresh = self.checked(source, index, config)
        if not isinstance(replacements, Mapping):
            raise GameAssetError('contract', 'FPAC rebuild requires a native member replacement mapping')
        edits = {fresh.member(key).name: stream for key, stream in replacements.items()}
        try:
            output.rebuild_streams(source, target, fresh.state[0], edits)
        except (ValueError, OSError) as error:
            raise GameAssetError('archive', 'Could not rebuild the verified FPAC membership and offsets') from error
