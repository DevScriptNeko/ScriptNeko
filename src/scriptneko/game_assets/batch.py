# SPDX-License-Identifier: GPL-3.0-only
"""Private optional synchronous archive batch prototype, not an SDK declaration.

Format-specific providers remain responsible for complete source/state checks.
Generic public member facts are descriptive, never trusted native extents.
"""
from contextvars import ContextVar
from io import BytesIO
import math
import threading
from types import MappingProxyType
import unicodedata

from scriptneko.game_assets.contracts import (ArchiveIndex, ArchiveMember, GameAssetError,
    MAX_ARCHIVE_MEMBERS, MAX_ARCHIVE_BYTES, MAX_MEMBER_BYTES, asset_identity, configuration, member_name)
from scriptneko.game_assets.registry import _BoundedWriter, _ReadOnlyStream, _callback, _cancel, _invoke

_ACTIVE = ContextVar('private_archive_batches', default=())


def fail(message):
    raise GameAssetError('contract', message)


def plain_config(value, depth=0, budget=None):
    """Exact JSON types only: a provider cannot add callback-bearing objects."""
    if budget is None:
        budget = [0, 0]
    budget[0] += 1
    if depth > 16 or budget[0] > 10000:
        fail('Archive batch configuration exceeds its structural bounds')
    kind = type(value)
    if value is None:
        return ('null',)
    if kind is bool:
        return ('bool', value)
    if kind is int:
        if abs(value) >= 1 << 53:
            fail('Archive batch configuration integer exceeds JSON precision')
        return ('int', value)
    if kind is float:
        if not math.isfinite(value):
            fail('Archive batch configuration number is not finite')
        return ('float', value)
    if kind is str:
        if len(value) > 64000:
            fail('Archive batch configuration text exceeds its bounds')
        try:
            size = len(value.encode('utf-8'))
        except UnicodeError as error:
            raise GameAssetError('contract', 'Archive batch configuration text is invalid') from error
        budget[1] += size
        if size > 64000 or budget[1] > 256 * 1024 or '\0' in value:
            fail('Archive batch configuration text exceeds its bounds')
        return ('str', value)
    if kind is list:
        if len(value) > 10000:
            fail('Archive batch configuration list exceeds its bounds')
        return ('list', tuple(plain_config(item, depth + 1, budget) for item in value))
    if kind is dict:
        if len(value) > 10000:
            fail('Archive batch configuration object exceeds its bounds')
        if any(type(key) is not str or len(key) > 200 or '\0' in key for key in value):
            fail('Archive batch configuration keys changed')
        return ('dict', tuple((plain_config(key, depth + 1, budget), plain_config(value[key], depth + 1, budget))
                              for key in sorted(value)))
    fail('Archive batch configuration gained a non-JSON callback-bearing value')


def index_capture(index, identity):
    """Bound generic fields/lookup aliases; opaque format state stays provider-owned."""
    try:
        if type(index) is not ArchiveIndex:
            fail('Archive batch requires an exact ArchiveIndex')
        fields = object.__getattribute__(index, '__dict__')
        if type(fields) is not dict or set(fields) != {'codec_id', 'members', 'state', 'api_version', '_members_by_key'}:
            fail('Archive batch index fields are missing or unknown')
        codec_id, members, state, api, lookup = (fields[key] for key in
            ('codec_id', 'members', 'state', 'api_version', '_members_by_key'))
        if type(codec_id) is not str or codec_id != identity or type(api) is not int or api != 1:
            fail('Archive batch index identity or API changed')
        if type(members) is not tuple or len(members) > MAX_ARCHIVE_MEMBERS or type(lookup) is not MappingProxyType:
            fail('Archive batch index tuple or lookup changed')
        rows, originals, keys, names, total = [], {}, set(), set(), 0
        for member in members:
            if type(member) is not ArchiveMember:
                fail('Archive batch members require exact SDK types')
            values = object.__getattribute__(member, '__dict__')
            if type(values) is not dict or set(values) != {'key', 'name', 'size', 'state'}:
                fail('Archive batch member fields are missing or unknown')
            key, name, size, opaque = (values[field] for field in ('key', 'name', 'size', 'state'))
            if (type(key) is not str or not 1 <= len(key) <= 200 or key in keys
                    or type(name) is not str or type(size) is not int or not 0 <= size <= MAX_MEMBER_BYTES):
                fail('Archive batch member identity, name or size changed')
            member_name(name)
            portable = unicodedata.normalize('NFC', name).casefold()
            if portable in names:
                fail('Archive batch names collide portably')
            total += size
            if total > MAX_ARCHIVE_BYTES:
                fail('Archive batch member aggregate exceeds its native bound')
            keys.add(key); names.add(portable); originals[key] = member
            rows.append((key, name, size, id(opaque), id(member)))
        seen = set()
        for position, key in enumerate(lookup):
            if position >= len(rows) or type(key) is not str or key in seen or key not in originals:
                fail('Archive batch lookup has duplicate, unknown or excess keys')
            if lookup[key] is not originals[key]:
                fail('Archive batch lookup alias differs from its member tuple')
            seen.add(key)
        if seen != keys:
            fail('Archive batch lookup is incomplete')
        # An arbitrary mapping hidden behind MappingProxyType may call back.
        # Recheck every previously captured ordinary scalar/reference afterward.
        if any(object.__getattribute__(index, key) is not value for key, value in
               (('members', members), ('state', state), ('_members_by_key', lookup))):
            fail('Archive batch index changed during lookup capture')
        if object.__getattribute__(index, 'codec_id') != codec_id or type(object.__getattribute__(index, 'api_version')) is not int or object.__getattribute__(index, 'api_version') != api:
            fail('Archive batch index scalars changed during lookup capture')
        for row, member in zip(rows, members):
            if (type(member.key) is not str or type(member.name) is not str or type(member.size) is not int
                    or (member.key, member.name, member.size, id(member.state), id(member)) != row):
                fail('Archive batch member changed during lookup capture')
        return (codec_id, api, id(state), id(members), id(lookup), tuple(rows))
    except GameAssetError:
        raise
    except (AttributeError, TypeError, ValueError, KeyError, RuntimeError, OverflowError, OSError, UnicodeError) as error:
        raise GameAssetError('contract', 'Archive batch index cannot be captured safely') from error


class _LiveWriter:
    """Revoke every public operation before handing immutable bytes to consumer."""
    def __init__(self, output, maximum, owner):
        self._writer, self._owner, self._live = _BoundedWriter(output, maximum), owner, True

    def _check(self):
        if not self._live or self._owner.thread != threading.get_ident():
            self._owner.violation('Archive batch writer is closed or used by another thread')
        _cancel()

    def write(self, data):
        self._check(); return self._writer.write(data)

    def seek(self, offset, whence=0):
        self._check(); return self._writer.seek(offset, whence)

    def tell(self):
        self._check(); return self._writer.tell()

    def truncate(self, size=None):
        self._check(); return self._writer.truncate(size)

    def flush(self):
        self._check(); return self._writer.flush()

    def writable(self):
        self._check(); return True

    def seekable(self):
        self._check(); return True

    @property
    def closed(self):
        return not self._live

    def revoke(self):
        self._live = False


class _MemberOutput:
    def __init__(self, owner, row):
        self.owner, self.row = owner, row
        self.entered = self.exited = False
        self.buffer = self.writer = None

    def __enter__(self):
        owner = self.owner
        owner.check()
        if owner.pending is not self or owner.active is not None or self.entered or self.exited:
            owner.violation('Archive batch output context is reused, nested or escaped')
        self.entered, owner.active = True, self
        try:
            owner.assert_index()
            if owner.before_member is not None:
                member = owner.description(self.row)
                result = _invoke(owner.before_member, member)
                owner.assert_description(member, self.row)
                if result is not None:
                    owner.violation('Archive batch before_member must return None synchronously')
                owner.assert_index()
            # Capacity callback has finished successfully before allocation.
            owner.check()
            self.buffer = BytesIO()
            self.writer = _LiveWriter(self.buffer, self.row[2], owner)
            return self.writer
        except BaseException:
            owner.failed = True
            self.dispose()
            owner.active = None
            raise

    def dispose(self):
        if self.writer is not None:
            self.writer.revoke()
        if self.buffer is not None:
            self.buffer.close()

    def __exit__(self, kind, value, traceback):
        owner = self.owner
        if self.exited or not self.entered or owner.active is not self:
            owner.violation('Archive batch output context exit is incomplete or repeated')
        self.exited = True
        try:
            if kind is not None:
                owner.failed = True
                return False
            owner.check()
            if self.writer is None or self.writer._writer.size != self.row[2]:
                owner.violation('Archive batch member output is incomplete')
            raw = self.buffer.getvalue()
            if type(raw) is not bytes or len(raw) != self.row[2]:
                owner.violation('Archive batch member buffer differs from its exact size')
            self.dispose()
            owner.assert_index()
            member = owner.description(self.row)
            result = _invoke(owner.consumer, member, raw)
            owner.assert_description(member, self.row)
            if result is not None:
                owner.violation('Archive batch consumer must return None synchronously')
            owner.assert_index()
            owner.position += 1
            return False
        except BaseException:
            owner.failed = True
            raise
        finally:
            self.dispose()
            owner.active, owner.pending = None, None


class _Outputs:
    def __init__(self, index, identity, snapshot, rows, consumer, before_member):
        self.index, self.identity, self.snapshot = index, identity, snapshot
        self.rows, self.consumer, self.before_member = rows, consumer, before_member
        self.position, self.pending, self.active = 0, None, None
        self.failed = self.sealed = False
        self.thread = threading.get_ident()

    def violation(self, message):
        self.failed = True
        fail(message)

    def check(self):
        if self.failed or self.sealed or self.thread != threading.get_ident():
            self.violation('Archive batch is failed, closed or used by another thread')
        _cancel()

    def assert_index(self, *, complete=False):
        if complete:
            changed = index_capture(self.index, self.identity) != self.snapshot
        else:
            # O(1) inside each output callback. Full graph capture belongs to
            # the transaction boundaries; scanning55k members per output would
            # replace one quadratic cost with another. All output identities,
            # sizes and descriptions come from the captured primitive rows.
            try:
                changed = (type(self.index) is not ArchiveIndex
                    or type(self.index.api_version) is not int or self.index.api_version != self.snapshot[1]
                    or type(self.index.codec_id) is not str or self.index.codec_id != self.snapshot[0]
                    or id(self.index.state) != self.snapshot[2] or id(self.index.members) != self.snapshot[3]
                    or id(self.index._members_by_key) != self.snapshot[4])
            except (AttributeError, TypeError, ValueError, OverflowError) as error:
                raise GameAssetError('contract', 'Archive batch public index fields changed') from error
        if changed:
            self.violation('Archive batch public index changed during callbacks')

    @staticmethod
    def description(row):
        # Host callbacks need only stable public identity/name/size. Opaque
        # format state and any native offsets are deliberately not exposed here.
        return ArchiveMember(row[0], row[1], row[2])

    def assert_description(self, member, row):
        fields = object.__getattribute__(member, '__dict__')
        if (type(fields) is not dict or set(fields) != {'key', 'name', 'size', 'state'}
                or type(member.key) is not str or type(member.name) is not str or type(member.size) is not int
                or (member.key, member.name, member.size) != (row[0], row[1], row[2]) or member.state is not None):
            self.violation('Archive batch callback changed its member description')

    def open(self, key):
        self.check()
        if (self.pending is not None or self.active is not None or self.position >= len(self.rows)
                or type(key) is not str or key != self.rows[self.position][0]):
            self.violation('Archive batch factory key is duplicate, unexpected, nested or out of order')
        self.pending = _MemberOutput(self, self.rows[self.position])
        return self.pending

    def finish(self):
        self.check()
        if self.pending is not None or self.active is not None or self.position != len(self.rows):
            self.violation('Archive batch did not close and consume every requested output')
        self.assert_index(complete=True)
        self.sealed = True

    def abort(self):
        self.sealed = True
        if self.pending is not None:
            self.pending.dispose()


def read_members(registry, identity, source, index, member_keys, consumer, config=None, *, version=None, before_member=None):
    """Provisional synchronous transaction; successful consumers are not commits.

    Optional provider shape: batch_read_api_version=1 and
    read_members(source,index,keys,open_output,config)->None. It must privately
    validate its complete native/public/config authority before the first
    output, then close source/body/metadata proofs after all consumer callbacks.
    The caller must not publish staging files until this function returns None.
    """
    identity = asset_identity(identity)
    snapshot = index_capture(index, identity)
    if type(member_keys) not in (tuple, list) or len(member_keys) > MAX_ARCHIVE_MEMBERS:
        fail('Archive batch requires a bounded exact tuple/list of keys')
    keys = tuple(member_keys)
    rows_by_key = {row[0]: row for row in snapshot[-1]}
    if any(type(key) is not str or key not in rows_by_key for key in keys) or len(set(keys)) != len(keys):
        fail('Archive batch requested duplicate, malformed or unknown keys')
    rows = tuple(rows_by_key[key] for key in keys)
    selected = configuration({} if config is None else config)
    config_snapshot = plain_config(selected)
    _callback(consumer)
    if before_member is not None:
        _callback(before_member)
    token_key = (id(registry), id(source))
    active = _ACTIVE.get()
    if token_key in active:
        fail('Archive batch cannot reenter the same registry/source transaction')
    token = _ACTIVE.set((*active, token_key))
    outputs = _Outputs(index, identity, snapshot, rows, consumer, before_member)
    try:
        outputs.assert_index(complete=True)
        codec = registry.get_archive_codec(identity, version)
        api = getattr(codec, 'batch_read_api_version', None)
        if api is not None and (type(api) is not int or api != 1):
            fail('Optional archive batch API must be exact integer1')
        outputs.assert_index(complete=True)
        if not keys:
            outputs.finish()
            return None
        if api is None:
            # Keep the genuine existing public per-member invocation/lifecycle
            # semantics. Even fallback outputs use the same capacity/consumer
            # and revocation guards; an invalid opted-in provider never falls back.
            for key in keys:
                with outputs.open(key) as writer:
                    registry.read_member(identity, source, index, key, writer, selected, version=version)
        else:
            callback = getattr(codec, 'read_members', None)
            _callback(callback)
            stream = _ReadOnlyStream(source, MAX_ARCHIVE_BYTES)
            stream.seek(0)
            outputs.assert_index(complete=True)
            result = _invoke(callback, stream, index, keys, outputs.open, selected)
            if result is not None:
                outputs.violation('Archive batch provider must return None synchronously')
        if plain_config(selected) != config_snapshot:
            outputs.violation('Archive batch provider changed its captured configuration')
        outputs.finish()
        return None
    finally:
        outputs.abort()
        _ACTIVE.reset(token)
