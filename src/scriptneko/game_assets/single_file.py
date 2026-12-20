"""Bounded archive view of one native file, without a container or path access."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256

from .contracts import (ArchiveIndex, ArchiveMember, GameAssetError,
                        MAX_MEMBER_BYTES, asset_identity, asset_version)


CHUNK = 1024 * 1024


def _error(message, code="contract"):
    raise GameAssetError(code, message)


def _size(stream):
    try:
        saved = stream.tell()
        stream.seek(0, 2)
        size = stream.tell()
        stream.seek(saved)
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError("contract", "A seekable binary source stream is required") from error
    if type(size) is not int or size < 0:
        _error("A native source reported an invalid length")
    if size > MAX_MEMBER_BYTES:
        _error("A single native file exceeds the member byte budget", "limit")
    return size


def _blocks(source, size):
    try:
        source.seek(0)
        while size:
            limit = min(CHUNK, size)
            raw = source.read(limit)
            if type(raw) is not bytes or not 0 < len(raw) <= limit:
                _error("A native source is truncated or violates bounded binary reads")
            yield raw
            size -= len(raw)
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError("contract", "A readable binary source stream is required") from error


def _digest(source, size):
    digest = sha256()
    for raw in _blocks(source, size):
        digest.update(raw)
    return digest.digest()


def _write(output, raw):
    try:
        if output.write(raw) != len(raw):
            _error("The native output did not accept the complete binary block")
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError("contract", "A writable binary output stream is required") from error


def _copy(source, size, output, expected_digest=None):
    # Validate output even when the native file is empty.
    _write(output, b"")
    digest = sha256() if expected_digest is not None else None
    for raw in _blocks(source, size):
        _write(output, raw)
        if digest is not None:
            digest.update(raw)
    if digest is not None and (digest.digest() != expected_digest or _size(source) != size):
        _error("The native source changed while it was being copied", "conflict")


@dataclass(frozen=True)
class _Snapshot:
    codec_id: str
    version: str
    name: str
    size: int
    digest: bytes
    members: tuple


class SingleFileArchiveCodec:
    """Expose a loose native file as member ``0`` and export its raw bytes.

    The configuration contains exactly ``member_name``: a portable relative
    name validated by the same policy as every archive member. All content is
    streamed in bounded blocks. An inspected index belongs to its codec,
    version, configuration and SHA-256 source snapshot.
    """
    api_version = 1
    can_write = True

    def __init__(self, codec_id, version="1.0.0"):
        self.codec_id = asset_identity(codec_id)
        self.version = asset_version(version)

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or set(config) != {"member_name"}:
            _error("Single native files require exactly one member_name", "config")
        try:
            ArchiveMember("0", config["member_name"], 0)
        except UnicodeError as error:
            raise GameAssetError("config", "Native member names require valid Unicode") from error

    def inspect(self, source, config):
        self.validate_config(config)
        size = _size(source)
        members = (ArchiveMember("0", config["member_name"], size),)
        state = _Snapshot(self.codec_id, self.version, config["member_name"], size,
                          _digest(source, size), members)
        return ArchiveIndex(self.codec_id, members, state)

    def _checked(self, source, index, config):
        self.validate_config(config)
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id
                or type(index.state) is not _Snapshot or index.members is not index.state.members
                or index.state.codec_id != self.codec_id or index.state.version != self.version):
            _error("A single native operation requires its original codec index")
        state = index.state
        if config["member_name"] != state.name or _size(source) != state.size:
            _error("The native source or configuration changed after inspection", "conflict")
        if _digest(source, state.size) != state.digest:
            _error("The native source changed after inspection", "conflict")
        return state

    def read_member(self, source, index, member_key, output, config):
        state = self._checked(source, index, config)
        index.member(member_key)
        if source is output:
            _error("The member output must be separate from its native source")
        _copy(source, state.size, output, state.digest)

    def rebuild(self, source, index, replacements, output, config):
        state = self._checked(source, index, config)
        if source is output or not isinstance(replacements, Mapping):
            _error("Native rebuild requires a separate output and a stream mapping")
        if any(type(key) is not str or key != "0" for key in replacements):
            _error("The replacement references an unknown native member", "unknown_member")
        replacement = replacements.get("0", source)
        if replacements and (replacement is source or replacement is output):
            _error("A replacement stream must be separate from source and output")
        size = _size(replacement)
        _copy(replacement, size, output, state.digest if not replacements else None)
