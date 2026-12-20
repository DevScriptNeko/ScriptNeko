"""Locale-gated virtual document over multiple native Yarn TextAssets.

The host sees one member, so a translated shared line can update every native
copy atomically while unselected languages remain untouched.
SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import dataclass
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .archive import _aliases, _size, _write
from .freeze import configuration as capture_config, mapping as capture_map
from .locale_package import LocaleSerializedPackage, VARIANT as BASE_VARIANT
from .snapshot import same
from .yarn_bundle import YarnBundleFormat, VARIANT as BUNDLE_VARIANT, MAX_TOTAL, pack, unpack

VARIANT = 'serialized-yarn-en-us-deduplicated-v1'
MEMBER_KEY, MEMBER_NAME = 'locale-en-US', 'locale/en-US.yarnbundle'


def fail(code, message): raise GameAssetError(code, message)


@dataclass(frozen=True)
class Snapshot:
    base_index: ArchiveIndex
    bundle_size: int
    bundle_digest: bytes


class LocaleBundledPackage:
    api_version, version, codec_id, can_write = 2, '1.0.0', 'vn_unity_container:serialized-yarn-bundle', True

    def __init__(self, cancellation=None):
        self.base = LocaleSerializedPackage(cancellation)
        self.adapter = YarnBundleFormat()

    @staticmethod
    def base_config(config):
        try: value = capture_config(config)
        except ValueError as error: raise GameAssetError('config', 'Invalid bundle package config') from error
        if not isinstance(value, Mapping) or value.get('variant') != VARIANT:
            fail('config', 'Select the exact deduplicated locale variant')
        result = dict(value); result['variant'] = BASE_VARIANT
        LocaleSerializedPackage.validate_config(result)
        return result

    def validate_config(self, config):
        self.base_config(config)

    def validate_context(self, config, *, context):
        self.base.validate_context(self.base_config(config), context=context)

    @staticmethod
    def format_config(config):
        return {'variant': BUNDLE_VARIANT, 'unity_version': config['unity_version']}

    def materialize(self, sources, base_index, config):
        primary = sources[config['asset_file']]
        witnesses = dict(base_index.state.member_digests)
        entries = []
        for member in base_index.members:
            offset = base_index.state.native_index.state.data_offset + member.state.relative_offset
            raw = self.base.native.read(primary, offset, member.size)
            if sha256(raw).digest() != witnesses[member.key]:
                fail('conflict', 'Native Yarn member changed during bundle projection')
            entries.append((member.key, raw))
        try: return pack(tuple(entries))
        except Exception as error: raise GameAssetError('variant', 'Could not assemble bounded Yarn bundle') from error

    def inspect(self, sources, config, *, context):
        try: config, sources = capture_config(config), capture_map(sources, 2)
        except ValueError as error: raise GameAssetError('mapping', 'Invalid locale bundle sources') from error
        base_cfg = self.base_config(config)
        index = self.base.inspect(sources, base_cfg, context=context)
        body = self.materialize(sources, index, base_cfg)
        try: self.adapter.parse(body, self.format_config(config))
        except Exception as error: raise GameAssetError('variant', 'Invalid selected Yarn bundle') from error
        self.base.checked(sources, index, base_cfg, context)
        member = ArchiveMember(MEMBER_KEY, MEMBER_NAME, len(body))
        return ArchiveIndex(self.codec_id, (member,), Snapshot(index, len(body), sha256(body).digest()))

    def checked(self, sources, index, config, context):
        fresh = self.inspect(sources, config, context=context)
        if (type(index) is not ArchiveIndex or not same(index, fresh)
                or any(index._members_by_key.get(member.key) is not member for member in index.members)):
            fail('conflict', 'Locale bundle source or context changed')
        return fresh

    def read_member(self, sources, index, member_key, output, config, *, context):
        try: config, sources = capture_config(config), capture_map(sources, 2)
        except ValueError as error: raise GameAssetError('mapping', 'Invalid locale bundle sources') from error
        if type(member_key) is not str or member_key != MEMBER_KEY: fail('unknown_member', 'Unknown locale bundle member')
        fresh = self.checked(sources, index, config, context)
        if any(_aliases(source, output) for source in sources.values()):
            fail('stream', 'Bundle output must be independent')
        body = self.materialize(sources, fresh.state.base_index, self.base_config(config))
        if len(body) != fresh.state.bundle_size or sha256(body).digest() != fresh.state.bundle_digest:
            fail('conflict', 'Locale bundle changed while reading')
        _write(output, body)
        self.checked(sources, index, config, context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        try:
            config, sources = capture_config(config), capture_map(sources, 2)
            replacements, outputs = capture_map(replacements, 1), capture_map(outputs, 2)
        except ValueError as error: raise GameAssetError('mapping', 'Invalid locale bundle rebuild inputs') from error
        fresh = self.checked(sources, index, config, context)
        if set(replacements) - {MEMBER_KEY}: fail('unknown_member', 'Unknown locale bundle replacement')
        changes = {}
        if replacements:
            incoming = replacements[MEMBER_KEY]
            if any(_aliases(incoming, stream) for stream in [*sources.values(), *outputs.values()]):
                fail('stream', 'Bundle replacement must be independent')
            count = _size(incoming)
            if count > MAX_TOTAL: fail('limit', 'Bundle replacement exceeds its byte limit')
            raw = self.base.native.read(incoming, 0, count)
            if _size(incoming) != count or self.base.native.read(incoming, 0, count) != raw:
                fail('conflict', 'Bundle replacement changed during capture')
            base_body = self.materialize(sources, fresh.state.base_index, self.base_config(config))
            cfg = self.format_config(config)
            try:
                before, after = self.adapter.parse(base_body, cfg), self.adapter.parse(raw, cfg)
                if tuple(u.key for u in before.units) != tuple(u.key for u in after.units):
                    fail('variant', 'Edited bundle changed its admitted identities')
                targets = {left.key: right.source for left, right in zip(before.units, after.units, strict=True)
                           if left.source != right.source}
                if self.adapter.render(before, targets, cfg) != raw:
                    fail('variant', 'Edited bundle changed protected data or native layout')
                old_entries, new_entries = unpack(base_body), unpack(raw)
                if tuple(key for key, _ in old_entries) != tuple(key for key, _ in new_entries):
                    fail('variant', 'Edited bundle changed native member identities')
                changes = {key: BytesIO(updated) for (key, original), (_, updated) in zip(old_entries, new_entries, strict=True)
                           if original != updated}
            except GameAssetError:
                raise
            except Exception as error:
                raise GameAssetError('variant', 'Bundle replacement is not a safe canonical edit') from error
            if _size(incoming) != count or sha256(self.base.native.read(incoming, 0, count)).digest() != sha256(raw).digest():
                fail('conflict', 'Bundle replacement changed before output')
        self.base.rebuild(sources, fresh.state.base_index, changes, outputs, self.base_config(config), context=context)
        if replacements and (_size(incoming) != count or
                             sha256(self.base.native.read(incoming, 0, count)).digest() != sha256(raw).digest()):
            fail('conflict', 'Bundle replacement changed during output')
        self.checked(sources, index, config, context)
