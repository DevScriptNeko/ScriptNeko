"""Per-application codec registry and bounded host-owned stream calls."""
from collections.abc import Mapping
from dataclasses import replace
import inspect
import io
import unicodedata
from types import MappingProxyType

from .contracts import (ArchiveIndex, GameAssetError, GameProfile, ImageDocument,
                        ImageFrame, MAX_ARCHIVE_BYTES, MAX_MEMBER_BYTES,
                        MAX_IMAGE_BYTES, MAX_GAME_SOURCES, asset_identity, asset_version, configuration, member_name)
from .context import native_context_to_dict
from .packages import PACKAGE_CODEC_API_VERSION
from .profile_ids import canonical_profile_id

_CHUNK = 8 * 1024**2


def _cancel():
    from scriptneko.sdk._scope import current
    scope = current.get()
    if scope is not None:
        scope.cancellation.check()


def _callback(callback):
    target = getattr(callback, "__call__", callback) if not inspect.isfunction(callback) and not inspect.ismethod(callback) else callback
    if not callable(callback) or any(check(c) for c in (callback, target) for check in
                                    (inspect.iscoroutinefunction, inspect.isgeneratorfunction, inspect.isasyncgenfunction)):
        raise GameAssetError("contract", "Game asset callbacks must complete synchronously")


def _invoke(callback, *args, **kwargs):
    value = callback(*args, **kwargs)
    if inspect.isawaitable(value) or inspect.isgenerator(value) or inspect.isasyncgen(value):
        if inspect.iscoroutine(value) or inspect.isgenerator(value):
            value.close()
        raise GameAssetError("contract", "Game asset callbacks must complete synchronously")
    return value


def validate_configuration(adapter, config):
    """Optional SDK 2.10 preflight: pure, synchronous and independent of bytes."""
    callback = getattr(adapter, "validate_config", None)
    if callback is None:
        return
    _callback(callback)
    if _invoke(callback, configuration(config)) is not None:
        raise GameAssetError("contract", "Codec configuration validator must return None")


def validate_codec(codec, kind):
    asset_identity(getattr(codec, "codec_id", None))
    asset_version(getattr(codec, "version", None))
    expected_api = PACKAGE_CODEC_API_VERSION if kind == 'package' else 1
    if type(getattr(codec, "api_version", None)) is not int or codec.api_version != expected_api:
        raise GameAssetError("version", f"{kind.title()} codec requires API {expected_api}")
    if type(getattr(codec, "can_write", None)) is not bool:
        raise GameAssetError("contract", "Codec must declare can_write")
    if kind == "image" and type(getattr(codec, "parallel_decode", False)) is not bool:
        raise GameAssetError("contract", "Optional parallel_decode metadata must be boolean")
    if kind == "archive":
        batch_api = getattr(codec, "batch_read_api_version", None)
        if batch_api is not None:
            if type(batch_api) is not int or batch_api != 1:
                raise GameAssetError("contract", "Optional archive batch API must be exact integer 1")
            callback = getattr(codec, "read_members", None)
            _callback(callback)
            try:
                inspect.signature(callback).bind(*([None] * 5))
            except (ValueError, TypeError) as error:
                raise GameAssetError("contract", "Archive batch API1 requires five positional arguments") from error
    if kind == "package":
        batch_api = getattr(codec, "batch_read_api_version", None)
        if batch_api is not None:
            if type(batch_api) is not int or batch_api != 1:
                raise GameAssetError("contract", "Optional package batch API must be exact integer 1")
            callback = getattr(codec, "read_members", None)
            _callback(callback)
            try:
                inspect.signature(callback).bind(*([None] * 5), context=None)
            except (ValueError, TypeError) as error:
                raise GameAssetError("contract", "Package batch API1 requires five arguments and keyword context") from error
    for method in (("inspect", "read_member", "rebuild") if kind in ("archive", "package") else ("decode", "encode")):
        _callback(getattr(codec, method, None))
    if kind == 'package':
        for name, arity in (('validate_context', 1), ('inspect', 2), ('read_member', 5), ('rebuild', 5)):
            callback = getattr(codec, name, None)
            _callback(callback)
            try:
                signature = inspect.signature(callback)
                parameter = signature.parameters.get('context')
                if (parameter is None or parameter.kind is not inspect.Parameter.KEYWORD_ONLY
                        or parameter.default is not inspect.Parameter.empty):
                    raise ValueError('Required keyword-only context')
                signature.bind(*([None] * arity), context=None)
            except (ValueError, TypeError) as error:
                raise GameAssetError('contract', 'Package API 2 callbacks require keyword-only context', name) from error
    if getattr(codec, "validate_config", None) is not None:
        _callback(codec.validate_config)
    return codec


class _ReadOnlyStream:
    """Do not expose writable files, paths, descriptors or unbounded read()."""
    def __init__(self, stream, maximum):
        if not all(callable(getattr(stream, n, None)) for n in ("read", "seek", "tell")):
            raise GameAssetError("stream", "Input must be a seekable binary stream")
        try:
            position = stream.tell()
            stream.seek(0, io.SEEK_END)
            self.size = stream.tell()
            stream.seek(position)
        except (OSError, ValueError, TypeError, AttributeError) as error:
            raise GameAssetError("stream", "Input must be seekable") from error
        if type(self.size) is not int or not 0 <= self.size <= maximum:
            raise GameAssetError("limit", "Input stream exceeds its size limit")
        self._stream = stream

    def read(self, size=-1):
        _cancel()
        if type(size) is not int or size < -1:
            raise GameAssetError("stream", "Invalid binary read size")
        if size == -1:
            size = self.size - self.tell()
        if size > _CHUNK:
            raise GameAssetError("limit", "Read streams in chunks up to 8 MiB")
        result = self._stream.read(size)
        if type(result) is not bytes or len(result) > size:
            raise GameAssetError("stream", "Input returned an invalid binary chunk")
        return result

    def readinto(self, buffer):
        result = self.read(len(buffer))
        buffer[:len(result)] = result
        return len(result)

    def seek(self, offset, whence=io.SEEK_SET):
        _cancel()
        if type(offset) is not int or whence not in (io.SEEK_SET, io.SEEK_CUR, io.SEEK_END):
            raise GameAssetError("stream", "Invalid seek position")
        position = offset if whence == io.SEEK_SET else (self.tell() if whence == io.SEEK_CUR else self.size) + offset
        if not 0 <= position <= self.size:
            raise GameAssetError("stream", "Seek position exceeds input bounds")
        return self._stream.seek(position)

    def tell(self):
        return self._stream.tell()

    def readable(self):
        return True

    def writable(self):
        return False

    def seekable(self):
        return True


class _BoundedWriter:
    def __init__(self, output, maximum):
        if not all(callable(getattr(output, n, None)) for n in ("write", "seek", "tell", "truncate")):
            raise GameAssetError("stream", "Output must be a writable seekable binary stream")
        if output.tell() != 0:
            raise GameAssetError("stream", "Output stream must start at position zero")
        output.seek(0, io.SEEK_END)
        if output.tell() != 0:
            output.seek(0)
            raise GameAssetError("stream", "Output stream must be empty")
        self._stream, self.maximum, self.size = output, maximum, 0

    def write(self, data):
        _cancel()
        if not isinstance(data, (bytes, bytearray, memoryview)) or len(data) > _CHUNK:
            raise GameAssetError("limit", "Write binary chunks up to 8 MiB")
        end = self.tell() + len(data)
        if end > self.maximum:
            raise GameAssetError("limit", "Output stream exceeds its size limit")
        written = self._stream.write(data)
        if type(written) is not int or written != len(data):
            raise GameAssetError("stream", "Incomplete binary output write")
        self.size = max(self.size, end)
        return written

    def seek(self, offset, whence=io.SEEK_SET):
        _cancel()
        if type(offset) is not int or whence not in (io.SEEK_SET, io.SEEK_CUR, io.SEEK_END):
            raise GameAssetError("stream", "Invalid output seek position")
        position = offset if whence == io.SEEK_SET else (self.tell() if whence == io.SEEK_CUR else self.size) + offset
        if not 0 <= position <= self.maximum:
            raise GameAssetError("limit", "Seek position exceeds output bounds")
        return self._stream.seek(position)

    def tell(self):
        return self._stream.tell()

    def truncate(self, size=None):
        size = self.tell() if size is None else size
        if type(size) is not int or not 0 <= size <= self.maximum:
            raise GameAssetError("limit", "Truncate position exceeds output bounds")
        result = self._stream.truncate(size)
        self.size = size
        return result

    def flush(self):
        if callable(getattr(self._stream, "flush", None)):
            self._stream.flush()

    def writable(self):
        return True

    def seekable(self):
        return True


class GameAssetRegistry:
    def __init__(self):
        self._archives, self._images, self._profiles, self._packages = {}, {}, {}, {}

    def register_archive_codec(self, codec):
        self._register(self._archives, validate_codec(codec, "archive"), codec.codec_id)

    def register_image_codec(self, codec):
        self._register(self._images, validate_codec(codec, "image"), codec.codec_id)

    def register_package_codec(self, codec):
        self._register(self._packages, validate_codec(codec, "package"), codec.codec_id)

    def register_game_profile(self, profile):
        if type(profile) is not GameProfile:
            raise GameAssetError("profile", "Register a GameProfile value")
        self._register(self._profiles, profile, profile.profile_id)

    def register_lazy_codec(self, codec, kind):
        """Host-only lazy registration: discovery does not execute plugin code."""
        target = {'archive': self._archives, 'image': self._images, 'package': self._packages}.get(kind)
        if target is None:
            raise GameAssetError("contract", "Unknown codec kind")
        asset_identity(codec.codec_id)
        self._register(target, codec, codec.codec_id)

    def register_lazy_profile(self, identity, loader):
        asset_identity(identity)
        _callback(loader)
        self._register(self._profiles, loader, identity)

    @staticmethod
    def _register(target, value, identity):
        if identity in target:
            raise GameAssetError("duplicate", "Game asset identity is already registered", identity)
        target[identity] = value

    @staticmethod
    def _get(target, identity, version=None):
        try:
            value = target[identity]
        except (KeyError, TypeError) as error:
            raise GameAssetError("unknown_codec", "Game asset identity is unavailable", str(identity)) from error
        if version is not None and value.version != asset_version(version):
            raise GameAssetError("version", "Pinned codec version is unavailable", identity)
        return value

    def get_archive_codec(self, identity, version=None):
        return self._get(self._archives, identity, version)

    def get_image_codec(self, identity, version=None):
        return self._get(self._images, identity, version)

    def get_package_codec(self, identity, version=None):
        return self._get(self._packages, identity, version)

    def validate_package_config(self, identity, config, *, version=None):
        validate_configuration(self.get_package_codec(identity, version), config)

    @staticmethod
    def _package_context(codec, config, context):
        native_context_to_dict(context)
        if config is not None and not isinstance(config, Mapping):
            raise GameAssetError('config', 'Package configuration must be an object')
        config = configuration({} if config is None else config)
        if _invoke(codec.validate_context, config, context=context) is not None:
            raise GameAssetError('contract', 'Package context validator must return None')
        return config

    def validate_package_context(self, identity, config=None, *, context, version=None):
        """Pure package preflight; no native streams or default language pair."""
        self._package_context(self.get_package_codec(identity, version), config, context)

    def validate_archive_config(self, identity, config, *, version=None):
        validate_configuration(self.get_archive_codec(identity, version), config)

    def validate_image_config(self, identity, config, *, version=None):
        validate_configuration(self.get_image_codec(identity, version), config)

    def can_decode_parallel(self, identity, version=None):
        """A managed metadata lookup; disabled plugins cannot opt into workers."""
        value = getattr(self.get_image_codec(identity, version), "parallel_decode", False)
        if type(value) is not bool:
            raise GameAssetError("contract", "Optional parallel_decode metadata must be boolean", identity)
        return value

    def get_profile(self, identity, version=None):
        # A saved job pins the original provider ID in its manifest, intent
        # and profile snapshot. Keep that spelling without listing aliases.
        registered = canonical_profile_id(identity)
        if registered != identity and identity in self._profiles:
            registered = identity
        value = self._get(self._profiles, registered)
        value = _invoke(value) if callable(value) else value
        if type(value) is not GameProfile or value.profile_id != registered:
            raise GameAssetError("profile", "Profile registration changed identity")
        if version is not None and value.version != asset_version(version):
            raise GameAssetError("version", "Pinned profile version is unavailable", identity)
        return value if identity == registered else replace(value, profile_id=identity)

    def list_profiles(self):
        profiles = []
        for identity in sorted(self._profiles):
            try:
                profiles.append(self.get_profile(identity))
            except GameAssetError:
                continue
        return tuple(profiles)

    def inspect(self, identity, source, config=None, *, version=None):
        codec = self.get_archive_codec(identity, version)
        stream = _ReadOnlyStream(source, MAX_ARCHIVE_BYTES)
        stream.seek(0)
        index = _invoke(codec.inspect, stream, configuration(config or {}))
        if type(index) is not ArchiveIndex or index.codec_id != identity:
            raise GameAssetError("contract", "Archive codec returned an invalid index", identity)
        return index

    def read_member(self, identity, source, index, member_key, output, config=None, *, version=None):
        codec = self.get_archive_codec(identity, version)
        member = self._member(index, identity, member_key)
        stream, writer = _ReadOnlyStream(source, MAX_ARCHIVE_BYTES), _BoundedWriter(output, member.size)
        stream.seek(0)
        result = _invoke(codec.read_member, stream, index, member_key, writer, configuration(config or {}))
        if result is not None or writer.size != member.size:
            raise GameAssetError("contract", "Archive codec returned an incomplete member", member_key)

    def read_members(self, identity, source, index, member_keys, consumer, config=None, *, version=None, before_member=None):
        """Optional archive batch: consumers remain provisional until return."""
        from .batch import read_members
        return read_members(self, identity, source, index, member_keys, consumer, config,
                            version=version, before_member=before_member)

    @staticmethod
    def _member(index, identity, member_key):
        if type(index) is not ArchiveIndex or index.codec_id != identity:
            raise GameAssetError("contract", "Archive index identity mismatch")
        return index.member(member_key)

    def rebuild(self, identity, source, index, replacements, output, config=None, *, version=None):
        codec = self.get_archive_codec(identity, version)
        if not codec.can_write:
            raise GameAssetError("read_only", "Archive codec does not support native export", identity)
        if type(index) is not ArchiveIndex or index.codec_id != identity or not isinstance(replacements, Mapping):
            raise GameAssetError("contract", "Invalid archive rebuild inputs")
        streams = {}
        for key, replacement in replacements.items():
            self._member(index, identity, key)
            streams[key] = _ReadOnlyStream(replacement, MAX_MEMBER_BYTES)
            streams[key].seek(0)
        stream, writer = _ReadOnlyStream(source, MAX_ARCHIVE_BYTES), _BoundedWriter(output, MAX_ARCHIVE_BYTES)
        stream.seek(0)
        result = _invoke(codec.rebuild, stream, index, streams, writer, configuration(config or {}))
        if result is not None or writer.size == 0:
            raise GameAssetError("contract", "Archive codec did not write a complete native archive", identity)

    @staticmethod
    def _package_sources(sources):
        if not isinstance(sources, Mapping) or not 1 <= len(sources) <= MAX_GAME_SOURCES:
            raise GameAssetError('sources', f'A package requires 1 to {MAX_GAME_SOURCES} host-owned streams')
        if len({id(stream) for stream in sources.values()}) != len(sources):
            raise GameAssetError('stream', 'Package inputs must be distinct streams')
        streams = {}
        names = set()
        for name, stream in sources.items():
            member_name(name)
            normalized = unicodedata.normalize('NFC', name).casefold()
            if normalized in names:
                raise GameAssetError('sources', 'Package input names collide')
            names.add(normalized)
            streams[name] = _ReadOnlyStream(stream, MAX_ARCHIVE_BYTES)
            streams[name].seek(0)
        if sum(stream.size for stream in streams.values()) > MAX_ARCHIVE_BYTES:
            raise GameAssetError('limit', 'Package inputs exceed 16 GiB')
        return MappingProxyType(streams)

    def inspect_package(self, identity, sources, config=None, *, context, version=None):
        codec = self.get_package_codec(identity, version)
        config = self._package_context(codec, config, context)
        result = _invoke(codec.inspect, self._package_sources(sources), config, context=context)
        if type(result) is not ArchiveIndex or result.codec_id != identity:
            raise GameAssetError('contract', 'Package codec returned an invalid index', identity)
        return result

    def read_package_member(self, identity, sources, index, member_key, output, config=None, *, context, version=None):
        codec = self.get_package_codec(identity, version)
        config = self._package_context(codec, config, context)
        member = self._member(index, identity, member_key)
        reads = self._package_sources(sources)
        if any(output is source for source in sources.values()):
            raise GameAssetError('stream', 'Package output aliases a native input')
        writer = _BoundedWriter(output, member.size)
        result = _invoke(codec.read_member, reads, index, member_key,
                         writer, config, context=context)
        if result is not None or writer.size != member.size:
            raise GameAssetError('contract', 'Package codec returned an incomplete member', member_key)

    def read_package_members(self, identity, sources, index, member_keys, consumer, config=None, *, context, version=None, before_member=None):
        """Optional package batch: consumers remain provisional until return."""
        from .package_batch import read_members
        return read_members(self, identity, sources, index, member_keys, consumer, config,
                            context=context, version=version, before_member=before_member)

    def rebuild_package(self, identity, sources, index, replacements, outputs, config=None, *, context, version=None):
        codec = self.get_package_codec(identity, version)
        config = self._package_context(codec, config, context)
        if not codec.can_write:
            raise GameAssetError('read_only', 'Package codec does not support native export', identity)
        if (type(index) is not ArchiveIndex or index.codec_id != identity or not isinstance(sources, Mapping)
                or not isinstance(replacements, Mapping) or not isinstance(outputs, Mapping)
                or set(outputs) != set(sources)):
            raise GameAssetError('contract', 'Rebuild must provide every required package output')
        all_streams = [*sources.values(), *replacements.values(), *outputs.values()]
        if len({id(stream) for stream in all_streams}) != len(all_streams):
            raise GameAssetError('stream', 'Package sources, replacements and outputs must be distinct')
        reads = self._package_sources(sources)
        changes = {}
        for key, stream in replacements.items():
            self._member(index, identity, key)
            changes[key] = _ReadOnlyStream(stream, MAX_MEMBER_BYTES)
            changes[key].seek(0)
        writers = {}
        class PackageWriter(_BoundedWriter):
            def _admit(self, size):
                if sum(writer.size for writer in writers.values()) - self.size + size > MAX_ARCHIVE_BYTES:
                    raise GameAssetError('limit', 'Rebuilt native package exceeds 16 GiB')
            def write(self, raw):
                if not isinstance(raw, (bytes, bytearray, memoryview)):
                    raise GameAssetError('stream', 'Package output requires binary bytes')
                self._admit(max(self.size, self.tell() + len(raw)))
                return super().write(raw)
            def truncate(self, size=None):
                _cancel()
                target = self.tell() if size is None else size
                if type(target) is not int or not 0 <= target <= self.maximum:
                    raise GameAssetError('limit', 'Truncate position exceeds output bounds')
                self._admit(target)
                return super().truncate(target)
        for name, stream in outputs.items():
            writers[name] = PackageWriter(stream, MAX_ARCHIVE_BYTES)
        result = _invoke(codec.rebuild, reads, index, MappingProxyType(changes),
                         MappingProxyType(writers), config, context=context)
        if result is not None or any(writer.size == 0 for writer in writers.values()):
            raise GameAssetError('contract', 'Package codec did not write every native output', identity)

    def decode(self, identity, raw, config=None, *, version=None):
        if type(raw) is not bytes or not 1 <= len(raw) <= MAX_IMAGE_BYTES:
            raise GameAssetError("limit", "Native image must contain bounded bytes")
        document = _invoke(self.get_image_codec(identity, version).decode, raw, configuration(config or {}))
        if type(document) is not ImageDocument or document.codec_id != identity or document.raw != raw:
            raise GameAssetError("contract", "Image codec changed source identity")
        return document

    def encode(self, document, replacements, config=None, *, version=None):
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            raise GameAssetError("contract", "Invalid native image encode inputs")
        codec = self.get_image_codec(document.codec_id, version)
        if not codec.can_write:
            raise GameAssetError("read_only", "Image codec does not support native export", document.codec_id)
        frames = {f.frame_id: f for f in document.frames}
        for key, png in replacements.items():
            if key not in frames:
                raise GameAssetError("unknown_frame", "Image replacement key is absent", str(key))
            original = frames[key]
            ImageFrame(key, png, original.width, original.height)
        unchanged = not replacements
        original = document.raw
        output = _invoke(codec.encode, document, dict(replacements), configuration(config or {}))
        if type(output) is not bytes or not 1 <= len(output) <= MAX_IMAGE_BYTES:
            raise GameAssetError("limit", f"Encoded native image exceeds {MAX_IMAGE_BYTES // 1024**2} MiB")
        if unchanged and output != original:
            raise GameAssetError("contract", "An unedited image must retain its original native bytes")
        return output
