"""Game Asset API 1: native codecs and declarative, version-pinned game profiles.

Codecs receive host-owned streams, never host paths. Plugin code is trusted;
these envelopes bound data and capabilities, not Python execution privileges.
"""
from collections.abc import Mapping
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
import math
import json
import re
import struct
import unicodedata
from types import MappingProxyType
from typing import Any, BinaryIO, Protocol
from scriptneko.languages import locale

GAME_ASSET_API_VERSION = 1
MAX_GAME_SOURCES = 8192
LEGACY_GAME_SOURCES = 4096
MAX_GAME_PROFILE_BYTES = 16 * 1024**2
MAX_ARCHIVE_BYTES = 16 * 1024**3
MAX_ARCHIVE_MEMBERS = 100000
MAX_MEMBER_BYTES = 256 * 1024**2
MAX_IMAGE_BYTES = 128 * 1024**2
MAX_PNG_BYTES = 32 * 1024**2
MAX_IMAGE_FRAMES = 4096
MAX_IMAGE_PIXELS = 16000000
MAX_DOCUMENT_PIXELS = 128000000
_IDENTITY = re.compile(r"[a-z][a-z0-9_-]{0,63}:[a-z][a-z0-9_-]{0,63}\Z")
_VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?\Z")


class GameAssetError(ValueError):
    """A safe diagnostic, without native decoder internals or credentials."""
    def __init__(self, code, message, location=""):
        super().__init__(message)
        self.code, self.location = code, location


def asset_identity(value):
    if type(value) is not str or _IDENTITY.fullmatch(value) is None:
        raise GameAssetError("identity", "Identity must be namespaced as plugin_id:name")
    return value


def asset_version(value):
    if type(value) is not str or _VERSION.fullmatch(value) is None or len(value) > 100:
        raise GameAssetError("version", "A semantic version is required")
    return value


def member_name(value, *, pattern=False):
    """Reject paths that become ambiguous or escape when used by a host."""
    if (type(value) is not str or not value or len(value.encode("utf-8")) > 1024
            or "\\" in value or ":" in value or value.startswith("/")
            or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise GameAssetError("member_name", "Member name must be a safe relative POSIX path")
    for part in value.split("/"):
        if not part or part in (".", "..") or part.endswith((" ", ".")) or len(part.encode("utf-16-le")) > 510:
            raise GameAssetError("member_name", "Member name contains an unsafe path component")
        if not pattern and any(c in part for c in '*?<>|"'):
            raise GameAssetError("member_name", "Member name contains a reserved character")
        if re.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])", part.split(".", 1)[0]):
            raise GameAssetError("member_name", "Member name contains a reserved device name")
    return value


def _key(value):
    if type(value) is not str or not value or len(value) > 200 or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise GameAssetError("key", "Member/frame key must be bounded nonempty text")
    try:
        value.encode("utf-8")
    except UnicodeError as error:
        raise GameAssetError("key", "Member/frame key requires valid Unicode") from error


def _frozen_json(value, depth=0, budget=None):
    if budget is None:
        budget = [0, 0]
    budget[0] += 1
    if depth > 16 or budget[0] > 10000:
        raise GameAssetError("config", "Configuration exceeds structural limits")
    if value is None or type(value) in (bool, int):
        if type(value) is int and abs(value) >= 1 << 53:
            raise GameAssetError("config", "Configuration integer exceeds JSON precision")
        return value
    if type(value) is float and math.isfinite(value):
        return value
    if type(value) is str:
        try:
            size = len(value.encode("utf-8"))
        except UnicodeError as error:
            raise GameAssetError("config", "Configuration text requires valid Unicode") from error
        budget[1] += size
        if size > 64000 or budget[1] > 256 * 1024 or "\x00" in value:
            raise GameAssetError("config", "Configuration text exceeds limits")
        return value
    if isinstance(value, Mapping):
        if any(type(k) is not str or len(k) > 200 or "\x00" in k for k in value):
            raise GameAssetError("config", "Configuration keys must be bounded text")
        budget[1] += sum(len(k.encode("utf-8")) for k in value)
        if budget[1] > 256 * 1024:
            raise GameAssetError("config", "Configuration exceeds 256 KiB")
        return MappingProxyType({k: _frozen_json(v, depth + 1, budget) for k, v in value.items()})
    if type(value) in (list, tuple):
        return tuple(_frozen_json(v, depth + 1, budget) for v in value)
    raise GameAssetError("config", "Configuration must contain finite JSON values")


def configuration(value):
    """Return a fresh JSON-shaped value; callers cannot mutate profile config."""
    frozen = _frozen_json(value)
    def thaw(item):
        if isinstance(item, Mapping):
            return {k: thaw(v) for k, v in item.items()}
        if type(item) is tuple:
            return [thaw(v) for v in item]
        return item
    return thaw(frozen)


@dataclass(frozen=True)
class ArchiveMember:
    key: str
    name: str
    size: int
    state: Any = field(default=None, repr=False, compare=False)

    def __post_init__(self):
        _key(self.key)
        member_name(self.name)
        if type(self.size) is not int or not 0 <= self.size <= MAX_MEMBER_BYTES:
            raise GameAssetError("limit", "Archive member exceeds 256 MiB")


@dataclass(frozen=True)
class ArchiveIndex:
    codec_id: str
    members: tuple[ArchiveMember, ...]
    state: Any = field(default=None, repr=False, compare=False)
    api_version: int = 1
    _members_by_key: Mapping = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        asset_identity(self.codec_id)
        if type(self.api_version) is not int or self.api_version != 1:
            raise GameAssetError("version", "Archive index requires API 1")
        if type(self.members) is not tuple or len(self.members) > MAX_ARCHIVE_MEMBERS:
            raise GameAssetError("limit", "Archive index must contain at most 100000 members")
        keys, names, size = set(), set(), 0
        for member in self.members:
            if type(member) is not ArchiveMember:
                raise GameAssetError("contract", "Invalid archive member")
            portable = unicodedata.normalize("NFC", member.name).casefold()
            if member.key in keys or portable in names:
                raise GameAssetError("duplicate", "Duplicate or case-colliding archive member")
            keys.add(member.key)
            names.add(portable)
            size += member.size
        if size > MAX_ARCHIVE_BYTES:
            raise GameAssetError("limit", "Expanded archive exceeds 16 GiB")
        object.__setattr__(self, "_members_by_key", MappingProxyType({m.key: m for m in self.members}))

    def member(self, key):
        """Constant-time lookup; bulk archive import must not scan the directory per member."""
        try:
            return self._members_by_key[key]
        except (KeyError, TypeError) as error:
            raise GameAssetError("unknown_member", "Member key is absent from the archive", str(key)) from error


@dataclass(frozen=True)
class ImageFrame:
    frame_id: str
    png: bytes = field(repr=False)
    width: int
    height: int
    state: Any = field(default=None, repr=False, compare=False)

    def __post_init__(self):
        _key(self.frame_id)
        if (type(self.png) is not bytes or not 33 <= len(self.png) <= MAX_PNG_BYTES
                or self.png[:8] != b"\x89PNG\r\n\x1a\n" or self.png[12:16] != b"IHDR"
                or any(type(n) is not int or not 1 <= n <= 8192 for n in (self.width, self.height))
                or self.width * self.height > MAX_IMAGE_PIXELS
                or struct.unpack(">II", self.png[16:24]) != (self.width, self.height)):
            raise GameAssetError("image", "Frame requires bounded PNG bytes with matching dimensions")


@dataclass(frozen=True)
class ImageDocument:
    codec_id: str
    raw: bytes = field(repr=False)
    frames: tuple[ImageFrame, ...]
    state: Any = field(default=None, repr=False, compare=False)
    api_version: int = 1

    def __post_init__(self):
        asset_identity(self.codec_id)
        if type(self.api_version) is not int or self.api_version != 1:
            raise GameAssetError("version", "Image document requires API 1")
        if type(self.raw) is not bytes or not 1 <= len(self.raw) <= MAX_IMAGE_BYTES:
            raise GameAssetError("limit", f"Native image exceeds {MAX_IMAGE_BYTES // 1024**2} MiB")
        if type(self.frames) is not tuple or not 1 <= len(self.frames) <= MAX_IMAGE_FRAMES:
            raise GameAssetError("limit", "Image document requires bounded frames")
        keys, size, pixels = set(), 0, 0
        for frame in self.frames:
            if type(frame) is not ImageFrame or frame.frame_id in keys:
                raise GameAssetError("duplicate", "Invalid or duplicate image frame")
            keys.add(frame.frame_id)
            size += len(frame.png)
            pixels += frame.width * frame.height
        if size > 256 * 1024**2:
            raise GameAssetError("limit", "Decoded image frames exceed 256 MiB")
        if pixels > MAX_DOCUMENT_PIXELS:
            raise GameAssetError("limit", f"Decoded image frames exceed {MAX_DOCUMENT_PIXELS // 1000000} million pixels")


@dataclass(frozen=True)
class CodecRef:
    codec_id: str
    version: str
    config: Mapping = field(default_factory=dict)

    def __post_init__(self):
        asset_identity(self.codec_id)
        asset_version(self.version)
        if not isinstance(self.config, Mapping):
            raise GameAssetError("config", "Codec configuration must be an object")
        object.__setattr__(self, "config", _frozen_json(self.config))


@dataclass(frozen=True)
class GameAssetRule:
    pattern: str
    kind: str
    codec: CodecRef | None = None
    excludes: tuple[str, ...] = ()

    def __post_init__(self):
        try:
            member_name(self.pattern, pattern=True)
        except UnicodeError as error:
            raise GameAssetError("profile", "Native rule patterns require valid Unicode") from error
        if self.kind not in ("dialogue", "image", "passthrough"):
            raise GameAssetError("profile", "Unknown game asset kind")
        if (self.kind == "passthrough") != (self.codec is None) or (self.codec is not None and type(self.codec) is not CodecRef):
            raise GameAssetError("profile", "Editable asset rules require exactly one codec reference")
        if type(self.excludes) is not tuple or len(self.excludes) > 256:
            raise GameAssetError("profile", "Rule exclusions require a tuple of at most 256 portable patterns")
        for pattern in self.excludes:
            try:
                member_name(pattern, pattern=True)
            except UnicodeError as error:
                raise GameAssetError("profile", "Native rule exclusions require valid Unicode") from error
        if len(set(self.excludes)) != len(self.excludes):
            raise GameAssetError("duplicate", "Duplicate native rule exclusion")


def _asset_rules(rules):
    if type(rules) is not tuple or not 1 <= len(rules) <= 256 or any(type(rule) is not GameAssetRule for rule in rules):
        raise GameAssetError('profile', 'A native container requires 1 to 256 asset rules')
    if len({rule.pattern for rule in rules}) != len(rules):
        raise GameAssetError('duplicate', 'Duplicate native container rule')
    if sum(len(rule.excludes) for rule in rules) > 256:
        raise GameAssetError('limit', 'A native container permits at most 256 rule exclusion patterns in total')
    editable = tuple(rule for rule in rules if rule.kind != 'passthrough')
    for rule in rules:
        if rule.kind != 'passthrough' or any(token in rule.pattern for token in '*?['):
            continue
        if any(fnmatchcase(rule.pattern, selected.pattern)
               and not any(fnmatchcase(rule.pattern, excluded) for excluded in selected.excludes)
               for selected in editable):
            raise GameAssetError('unreachable_rule',
                'Literal passthrough rule is overridden by an editable rule; add its path to that editable rule\'s exclusions',
                rule.pattern)


@dataclass(frozen=True)
class GameSource:
    name: str
    archive: CodecRef
    rules: tuple[GameAssetRule, ...]
    sha256: str | None = None

    def __post_init__(self):
        member_name(self.name)
        if type(self.archive) is not CodecRef:
            raise GameAssetError("profile", "Game source requires an archive codec reference")
        _asset_rules(self.rules)
        if self.sha256 is not None and (type(self.sha256) is not str or re.fullmatch(r"[a-f0-9]{64}", self.sha256) is None):
            raise GameAssetError("profile", "Game source SHA-256 must be lowercase hexadecimal")


@dataclass(frozen=True)
class NativeFile:
    name: str
    sha256: str | None = None

    def __post_init__(self):
        member_name(self.name)
        if self.sha256 is not None and (type(self.sha256) is not str or re.fullmatch(r'[a-f0-9]{64}', self.sha256) is None):
            raise GameAssetError('profile', 'Native file SHA-256 must be lowercase hexadecimal')


@dataclass(frozen=True)
class GamePackage:
    """The primary name identifies the group and must be a required input."""
    name: str
    archive: CodecRef
    files: tuple[NativeFile, ...]
    rules: tuple[GameAssetRule, ...]

    def __post_init__(self):
        member_name(self.name)
        if type(self.archive) is not CodecRef:
            raise GameAssetError('profile', 'A package requires a pinned codec')
        if (type(self.files) is not tuple or not 1 <= len(self.files) <= MAX_GAME_SOURCES
                or any(type(item) is not NativeFile for item in self.files)):
            raise GameAssetError('profile', f'A package requires 1 to {MAX_GAME_SOURCES} native files')
        names = {unicodedata.normalize('NFC', item.name).casefold() for item in self.files}
        if len(names) != len(self.files) or self.name not in {item.name for item in self.files}:
            raise GameAssetError('profile', 'Package files must be unique and include the primary name')
        _asset_rules(self.rules)

@dataclass(frozen=True)
class GameProfile:
    profile_id: str
    version: str
    name: str
    engine: str
    edition: str
    sources: tuple[GameSource | GamePackage, ...]
    description: str = ""
    vndb_id: str | None = None
    source_locales: tuple[str, ...] | None = None

    def __post_init__(self):
        asset_identity(self.profile_id)
        asset_version(self.version)
        for value in (self.name, self.engine, self.edition):
            if type(value) is not str or not value.strip() or len(value) > 500 or "\x00" in value:
                raise GameAssetError("profile", "Profile name, engine and edition require bounded text")
        if type(self.description) is not str or len(self.description) > 4000 or "\x00" in self.description:
            raise GameAssetError("profile", "Invalid profile description")
        if self.vndb_id is not None and (type(self.vndb_id) is not str
                or re.fullmatch(r"v[1-9][0-9]*", self.vndb_id) is None):
            raise GameAssetError("profile", "VNDB identity must be a canonical game ID such as v123")
        if self.source_locales is not None:
            if (type(self.source_locales) is not tuple or not 1 <= len(self.source_locales) <= 64
                    or any(type(tag) is not str or not 1 <= len(tag) <= 128 for tag in self.source_locales)
                    or len(set(self.source_locales)) != len(self.source_locales)):
                raise GameAssetError('profile', 'Native source locales require unique bounded canonical tags')
            try:
                if any(locale(tag) != tag for tag in self.source_locales):
                    raise ValueError('Noncanonical source locale')
            except ValueError as error:
                raise GameAssetError('profile', 'Native source locales require unique bounded canonical tags') from error
        if type(self.sources) is not tuple or not 1 <= len(self.sources) <= MAX_GAME_SOURCES or any(type(s) not in (GameSource, GamePackage) for s in self.sources):
            raise GameAssetError("profile", f"Game profile requires 1 to {MAX_GAME_SOURCES} sources")
        if sum(1 if type(source) is GameSource else len(source.files) for source in self.sources) > MAX_GAME_SOURCES:
            raise GameAssetError("limit", f"Game profile exceeds {MAX_GAME_SOURCES} physical files")
        # Exact frozen source/file contracts have already validated their names
        # and hashes. Checking profile-wide collisions needs only those names,
        # not a fresh NativeFile (and repeated path validation) for each source.
        files = tuple(name for source in self.sources
                      for name in ((source.name,) if type(source) is GameSource
                                   else (item.name for item in source.files)))
        names = {unicodedata.normalize("NFC", name).casefold() for name in files}
        if len(names) != len(files):
            raise GameAssetError("duplicate", "Duplicate or case-colliding game source")
        if any("/".join(parts[:index]) in names for name in names
               for parts in (name.split("/"),) for index in range(1, len(parts))):
            raise GameAssetError("path", "A game source cannot also be another source's directory")
        # Raising the source-count budget must not multiply per-codec config
        # limits into an unbounded profile. The canonical snapshot is portable.
        metadata_size = 0
        for chunk in json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(',', ':')).iterencode(profile_to_dict(self)):
            metadata_size += len(chunk.encode('utf-8'))
            if metadata_size > MAX_GAME_PROFILE_BYTES:
                raise GameAssetError("limit", "Game profile metadata exceeds 16 MiB")


def profile_to_dict(profile):
    """Canonical portable profile snapshot. No plugin code or private state."""
    if type(profile) is not GameProfile:
        raise GameAssetError("profile", "Expected a GameProfile value")
    def reference(ref):
        return {"codec_id": ref.codec_id, "version": ref.version, "config": configuration(ref.config)}
    def source_value(source):
        rules = []
        for rule in source.rules:
            value = {"pattern": rule.pattern, "kind": rule.kind,
                     "codec": reference(rule.codec) if rule.codec else None}
            if rule.excludes:
                value["excludes"] = list(rule.excludes)
            rules.append(value)
        if type(source) is GamePackage:
            return {"name": source.name, "package": reference(source.archive), "rules": rules,
                    "files": [{"name": item.name, "sha256": item.sha256} for item in source.files]}
        return {"name": source.name, "archive": reference(source.archive), "sha256": source.sha256, "rules": rules}
    value = {"profile_id": profile.profile_id, "version": profile.version,
            "name": profile.name, "engine": profile.engine, "edition": profile.edition,
            "description": profile.description,
            "sources": [source_value(source) for source in profile.sources]}
    # Preserve every existing canonical snapshot when no external ID is set.
    # A present ID belongs to the immutable profile and its ordinary identity.
    if profile.vndb_id is not None:
        value["vndb_id"] = profile.vndb_id
    if profile.source_locales is not None:
        value['source_locales'] = list(profile.source_locales)
    return value


def profile_from_dict(value):
    """Validate community-authored JSON with one schema and no aliases."""
    def shape(obj, required, optional=()):
        if type(obj) is not dict or not set(required).issubset(obj) or set(obj) - set(required) - set(optional):
            raise GameAssetError("profile", "Invalid game profile object properties")
    def reference(obj):
        shape(obj, ("codec_id", "version"), ("config",))
        return CodecRef(obj["codec_id"], obj["version"], obj.get("config", {}))
    shape(value, ("profile_id", "version", "name", "engine", "edition", "sources"), ("description", "vndb_id", "source_locales"))
    if 'source_locales' in value and (type(value['source_locales']) is not list or not 1 <= len(value['source_locales']) <= 64):
        raise GameAssetError('profile', 'Native source locales require a nonempty bounded array')
    if "vndb_id" in value and value["vndb_id"] is None:
        raise GameAssetError("profile", "Omit an unknown VNDB game ID instead of using null")
    if type(value["sources"]) is not list or not 1 <= len(value["sources"]) <= MAX_GAME_SOURCES:
        raise GameAssetError("profile", "Invalid game profile source list")
    sources, physical_count = [], 0
    for source in value["sources"]:
        package = type(source) is dict and 'package' in source
        shape(source, ("name", "package", "rules", "files") if package else ("name", "archive", "rules"), () if package else ("sha256",))
        if type(source["rules"]) is not list or not 1 <= len(source["rules"]) <= 256:
            raise GameAssetError("profile", "Invalid game source rule list")
        rules = []
        for rule in source["rules"]:
            shape(rule, ("pattern", "kind"), ("codec", "excludes"))
            ref = reference(rule["codec"]) if rule.get("codec") is not None else None
            excludes = rule.get("excludes", [])
            if type(excludes) is not list or len(excludes) > 256:
                raise GameAssetError("profile", "Rule exclusions require an array of at most 256 portable patterns")
            rules.append(GameAssetRule(rule["pattern"], rule["kind"], ref, tuple(excludes)))
        if package:
            if type(source['files']) is not list or not 1 <= len(source['files']) <= MAX_GAME_SOURCES:
                raise GameAssetError('profile', 'Invalid package input files')
            physical_count += len(source['files'])
            if physical_count > MAX_GAME_SOURCES:
                raise GameAssetError('limit', f'Game profile exceeds {MAX_GAME_SOURCES} physical files')
            files = []
            for item in source['files']:
                shape(item, ('name',), ('sha256',))
                files.append(NativeFile(item['name'], item.get('sha256')))
            sources.append(GamePackage(source['name'], reference(source['package']), tuple(files), tuple(rules)))
        else:
            physical_count += 1
            if physical_count > MAX_GAME_SOURCES:
                raise GameAssetError('limit', f'Game profile exceeds {MAX_GAME_SOURCES} physical files')
            sources.append(GameSource(source["name"], reference(source["archive"]), tuple(rules), source.get("sha256")))
    return GameProfile(value["profile_id"], value["version"], value["name"], value["engine"],
                       value["edition"], tuple(sources), value.get("description", ""), value.get("vndb_id"),
                       tuple(value["source_locales"]) if "source_locales" in value else None)


class ArchiveCodec(Protocol):
    api_version: int
    codec_id: str
    version: str
    can_write: bool
    def inspect(self, source: BinaryIO, config: Mapping) -> ArchiveIndex: ...
    def read_member(self, source: BinaryIO, index: ArchiveIndex, member_key: str, output: BinaryIO, config: Mapping) -> None: ...
    def rebuild(self, source: BinaryIO, index: ArchiveIndex, replacements: Mapping[str, BinaryIO], output: BinaryIO, config: Mapping) -> None: ...


class ImageCodec(Protocol):
    """Pure native image transforms. Optional parallel_decode defaults to False.

    Declaring True promises that decode is safe for concurrent invocations,
    including independent configuration, native buffers and decoder state.
    The host never calls encode in parallel.
    """
    api_version: int
    codec_id: str
    version: str
    can_write: bool
    def decode(self, raw: bytes, config: Mapping) -> ImageDocument: ...
    def encode(self, document: ImageDocument, replacements: Mapping[str, bytes], config: Mapping) -> bytes: ...
