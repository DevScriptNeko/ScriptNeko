# SPDX-License-Identifier: GPL-3.0-only
"""Optional SDK2.23 batch read over one operation-private frozen v15 source.

The CID, wire and version match the new exact v15 provider. Consumers remain
provisional until synchronous return; no private stream escapes to a consumer.
Existing base/other engine providers and SDK code are unchanged.
"""
from types import MappingProxyType
from hashlib import sha256
import tempfile

from .archive import _aliases, _write, _size
from .serialized_v15 import (V15SerializedArchiveCodec, private_index, unchanged, native_lookup,
    MAX_MEMBERS, VARIANT, VERSION, fail)


def configuration(value):
    if type(value) is MappingProxyType: value = native_lookup(value)
    if (type(value) is not dict or len(value) != 2 or any(type(key) is not str for key in value)
            or set(value) != {'variant', 'unity_version'}
            or type(value['variant']) is not str or value['variant'] != VARIANT
            or type(value['unity_version']) is not str or value['unity_version'] != VERSION):
        fail('config', 'Exact v15 batch configuration requires its literal JSON object')
    return value, dict(value)


def unchanged_config(original, captured):
    _current, fresh = configuration(original)
    if fresh != captured: fail('config', 'Exact v15 batch configuration changed during callbacks')


class V15BatchArchiveCodec(V15SerializedArchiveCodec):
    batch_read_api_version = 1

    def read_member(self, source, index, member_key, output, config):
        # Capture the original graph before any stream/configuration callback.
        original, index = index, private_index(index)
        original_config, config = configuration(config)
        unchanged(original, index)
        if type(member_key) is not str or len(member_key) > 80 or _aliases(source, output):
            fail('stream', 'Exact v15 member output/key must be independent and bounded')
        member = index.member(member_key)
        try:
            # One fresh native proof establishes the complete captured graph.
            # The bounded copy then binds the exact operation-private bytes to
            # that proof; parent read_member need not reparse them twice again.
            self.checked(source, index, config)
            with tempfile.SpooledTemporaryFile(max_size=1024**2) as frozen:
                digest = sha256()
                for block in self.blocks(source, 0, index.state.size):
                    _write(frozen, block); digest.update(block)
                if digest.hexdigest() != index.state.source_sha256 or _size(source) != index.state.size:
                    fail('conflict', 'Exact v15 source changed while copying private member bytes')
                unchanged(original, index); unchanged_config(original_config, config)
                if _aliases(output, frozen): fail('stream', 'Exact v15 private member stream cannot alias output')
                offset = index.state.data_offset + member.state.relative_offset
                for block in self.blocks(frozen, offset, member.size): _write(output, block)
                self.check()
        finally:
            # Independent no-cancellation provider attempts complete source
            # closure even when work cancellation stays raised. Host wrappers
            # can still reject cancelled I/O; that remains a failed operation.
            try: V15SerializedArchiveCodec().checked(source, index, config)
            finally:
                try: unchanged(original, index)
                finally: unchanged_config(original_config, config)

    def read_members(self, source, index, keys, open_output, config):
        original, index = index, private_index(index)
        original_config, config = configuration(config)
        unchanged(original, index)
        if (type(keys) is not tuple or len(keys) > MAX_MEMBERS
                or any(type(key) is not str or len(key) > 80 for key in keys) or len(set(keys)) != len(keys)
                or not callable(open_output)):
            fail('contract', 'Exact v15 batch requires unique bounded keys and a synchronous output factory')
        members = tuple(index.member(key) for key in keys)
        try:
            with self.frozen_source(source, index, config) as frozen:
                unchanged(original, index); unchanged_config(original_config, config)
                for member in members:
                    self.check()
                    with open_output(member.key) as output:
                        if _aliases(output, source) or _aliases(output, frozen):
                            fail('stream', 'Exact v15 batch member outputs must be independent')
                        offset = index.state.data_offset + member.state.relative_offset
                        for block in self.blocks(frozen, offset, member.size): _write(output, block)
                # The frozen stream is private and has had no external write
                # reference. Validate its complete native SHA/graph once after
                # all outputs, rather than rehashing it for every member.
                self.checked(frozen, index, config)
                # All operations used only the captured private graph/config,
                # and only string keys escaped to synchronous output factories.
                # Consumers remain provisional until this whole transaction
                # returns. One mandatory complete original closure below
                # rejects late mutations without O(members squared) traversal.
        finally:
            # Attempt source closure even when the work cancellation remains
            # raised. Host wrappers may independently reject cancelled I/O;
            # either way a late failure cannot become a successful batch.
            try: V15SerializedArchiveCodec().checked(source, index, config)
            finally:
                try: unchanged(original, index)
                finally: unchanged_config(original_config, config)
