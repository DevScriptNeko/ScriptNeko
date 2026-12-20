# SPDX-License-Identifier: GPL-3.0-only
"""Private additive PCK batch transaction; historical single reads unchanged."""
from hashlib import md5, sha256

from scriptneko.sdk import ArchiveIndex, ArchiveMember

from . import archive as base


class GodotBatchArchiveCodec(base.GodotPCKArchiveCodec):
    version = '1.2.0'
    batch_read_api_version = 1

    def _strict_public(self, index, entry):
        if (type(index) is not ArchiveIndex
                or set(vars(index)) != {'codec_id', 'members', 'state', 'api_version', '_members_by_key'}):
            base._fail('index', 'PCK batch index fields are missing or unknown')
        self._whole(index, entry)
        for member in index.members:
            if type(member) is not ArchiveMember or set(vars(member)) != {'key', 'name', 'size', 'state'}:
                base._fail('index', 'PCK batch member fields are missing or unknown')
        members, lookup = self._root(index, entry)
        self._static_public(index, entry, members, lookup)
        return members, lookup

    def _static_public(self, index, entry, members, lookup):
        """Final typed record closure, without I/O, config or cancellation callbacks.

        The complete lookup was already validated by _whole. Its captured
        envelope and member tuple must remain the same. No public lookup can
        authorize an extent: native byte facts remain private throughout.
        """
        if (type(index) is not ArchiveIndex
                or set(vars(index)) != {'codec_id', 'members', 'state', 'api_version', '_members_by_key'}):
            base._fail('index', 'PCK batch index fields changed during closure')
        current_members, current_lookup = self._root(index, entry)
        if current_members is not members or current_lookup is not lookup:
            base._fail('index', 'PCK batch public envelopes changed during closure')
        for member, fact in zip(members, entry[4], strict=True):
            if type(member) is not ArchiveMember or set(vars(member)) != {'key', 'name', 'size', 'state'}:
                base._fail('index', 'PCK batch member fields changed during closure')
            key, name, size, state = base._fields(member, ArchiveMember, ('key', 'name', 'size', 'state'))
            values = (key, name, size,
                      base._fields(state, base._MemberState, ('ordinal', 'patch_offset', 'absolute_offset', 'md5')))
            if not base._equal(values, (self._key(fact[0]), fact[1], fact[3], self._member_state(fact))):
                base._fail('index', 'PCK batch public facts changed in a late callback')

    def read_members(self, source, index, keys, open_output, config):
        """Fresh immutable authority for one complete synchronous transaction.

        All requested native MD5/SHA values are captured before the first output
        callback. A second pass writes bytes and checks those values. A third
        pass closes every requested body after callbacks. Complete native
        metadata, public graph and configuration are checked at both ends.
        Consumers must keep their effects private until this method succeeds.
        """
        selector = base._configuration(config)
        if (type(keys) is not tuple or len(keys) > base.MAX_PUBLIC
                or any(type(key) is not str for key in keys) or len(set(keys)) != len(keys)):
            base._fail('contract', 'PCK batch keys require a bounded unique exact tuple')
        entry = self._metadata(source, selector)
        members, lookup = self._strict_public(index, entry)
        facts = tuple(entry[4][self._position(entry, key)] for key in keys)
        measured = []

        def close_public():
            # Each closure is attempted independently if another check fails.
            try:
                self._strict_public(index, entry)
            finally:
                try:
                    self._same_native(source, entry)
                finally:
                    try:
                        if not base._equal(base._configuration(config), selector):
                            base._fail('config', 'PCK batch configuration changed during callbacks')
                    finally:
                        self._static_public(index, entry, members, lookup)

        try:
            for fact in facts:
                self._checkpoint(source)
                weak, strong = self._digests(source, fact[2], fact[3])
                if weak != fact[4]:
                    base._fail('checksum', 'PCK batch native MD5 differs from stored metadata')
                measured.append((weak, strong))
            # Check the complete metadata again only at final closure. Native
            # extents below come solely from immutable parsed private facts.
            for key, fact, (expected_md5, expected_sha) in zip(keys, facts, measured, strict=True):
                self._checkpoint(source)
                with open_output(key) as output:
                    self._output(source, output)
                    weak, strong, position = md5(usedforsecurity=False), sha256(), 0
                    for block in self._blocks(source, fact[2], fact[3]):
                        weak.update(block)
                        strong.update(block)
                        position = self._write(output, block, position)
                    if (position != fact[3] or weak.digest() != expected_md5
                            or strong.digest() != expected_sha):
                        base._fail('source_changed', 'PCK batch native bytes changed during output')
            for fact, expected in zip(facts, measured, strict=True):
                self._checkpoint(source)
                if self._digests(source, fact[2], fact[3]) != expected:
                    base._fail('source_changed', 'PCK batch native bytes changed after callbacks')
        finally:
            close_public()
