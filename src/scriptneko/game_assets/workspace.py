"""Host-owned native game workspace: staged import, lineage and verified export.

This module is independent of HTTP, application tables and particular engines.
Original archives are immutable baselines; export changes are explicit inputs.
"""
from collections.abc import Mapping
from collections import OrderedDict, deque
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import contextmanager, ExitStack
from contextvars import copy_context
from dataclasses import dataclass
from fnmatch import fnmatchcase
from hashlib import sha256
import io
import json
import logging
import os
from pathlib import Path
import shutil
import re
import tempfile
import threading
import uuid

from scriptneko.paths import is_link_or_junction, within
from scriptneko.game_library.paths import GameLibraryPathError, pinned_child_directories

from scriptneko.formats.contracts import MAX_DOCUMENT_BYTES

from .contracts import (CodecRef, GameAssetError, GameProfile, MAX_ARCHIVE_BYTES, MAX_GAME_SOURCES,
                        MAX_ARCHIVE_MEMBERS, MAX_MEMBER_BYTES, MAX_IMAGE_BYTES, MAX_DOCUMENT_PIXELS, configuration, member_name,
                        profile_from_dict, profile_to_dict)
from .registry import validate_configuration
from .packages import GamePackage, profile_files, source_files, selected_containers
from .context import NativePackageContext, native_context_from_dict, native_context_to_dict
from .import_scope import ALL_IMPORT_KINDS, selected_import_kinds, validate_import_kinds

_CHUNK = 1024 * 1024
_MANIFEST_LIMIT = 64 * 1024 * 1024
_RESERVE = 128 * 1024 * 1024
_DECODE_WORKERS = 4
_DECODE_RAW_BUDGET = 128 * 1024 * 1024
_FRAME_LIMIT = 100000
_PROJECT_NATIVE_SUFFIX = '.sn-native'
_LOG = logging.getLogger(__name__)


def _native_document_path(source_id, name, *, for_project=False):
    if for_project and not Path(name).suffix:
        # Keep native names and member keys intact. A separate directory makes
        # the projected suffix safe even when an archive has both names.
        return f"documents/extensionless-{source_id}/{name}{_PROJECT_NATIVE_SUFFIX}"
    return f"documents/{source_id}/{name}"


@dataclass(frozen=True)
class InspectedSource:
    name: str
    size: int
    index: object
    bindings: tuple
    files: tuple


@dataclass(frozen=True)
class WorkspaceInspection:
    profile: GameProfile
    sources: tuple[InspectedSource, ...]
    native_export_supported: bool
    native_context: NativePackageContext
    import_kinds: tuple[str, ...] = ALL_IMPORT_KINDS

    def public(self):
        sources = []
        for source in self.sources:
            counts = {kind: sum(1 for _, rule in source.bindings if (rule.kind if rule else "passthrough") == kind)
                      for kind in ("dialogue", "image", "passthrough")}
            for name, size in source.files:
                primary = name == source.name
                sources.append({"name": name, "size": size, "members": len(source.index.members) if primary else 0,
                                **{kind: count if primary else 0 for kind, count in counts.items()}})
        return {"profile_id": self.profile.profile_id, "profile_version": self.profile.version,
                "native_context": native_context_to_dict(self.native_context),
                "import_kinds": list(self.import_kinds),
                "native_export_supported": self.native_export_supported, "sources": sources,
                "archive_bytes": sum(s["size"] for s in sources),
                "dialogue": sum(s["dialogue"] for s in sources),
                "image": sum(s["image"] for s in sources),
                "passthrough": sum(s["passthrough"] for s in sources)}


@dataclass(frozen=True)
class WorkspaceResult:
    root: Path
    manifest: dict

    @property
    def native_context(self):
        return native_context_from_dict(self.manifest['native_context'])


def _check(cancel):
    if cancel is None:
        return
    if callable(getattr(cancel, "check", None)):
        cancel.check()
    elif callable(cancel):
        if cancel():
            raise GameAssetError("cancelled", "Game asset operation was cancelled")
    else:
        raise GameAssetError("contract", "Cancellation must be a checker or predicate")


def _progress(callback, phase, **values):
    if callback is not None:
        try:
            callback({"phase": phase, **values})
        except Exception:
            # Progress observers cannot veto or undo a committed native export.
            _LOG.warning("game_asset_progress_observer_failed")


def _size(stream):
    try:
        position = stream.tell()
        stream.seek(0, io.SEEK_END)
        size = stream.tell()
        stream.seek(position)
    except (OSError, AttributeError, ValueError) as error:
        raise GameAssetError("stream", "Game sources must be seekable binary streams") from error
    if type(size) is not int or not 0 < size <= MAX_ARCHIVE_BYTES:
        raise GameAssetError("limit", "Game source exceeds the native archive size limit")
    return size


def _rule_matches(name, rule):
    return fnmatchcase(name, rule.pattern) and not any(fnmatchcase(name, pattern) for pattern in rule.excludes)


def _binding(member, rules):
    matches = [r for r in rules if r.kind != "passthrough" and _rule_matches(member.name, r)]
    if len(matches) > 1:
        raise GameAssetError("ambiguous_recipe", "Multiple editable recipe rules match a native member", member.name)
    if matches:
        return matches[0]
    return next((r for r in rules if r.kind == "passthrough" and _rule_matches(member.name, r)), None)


def _inspect_container(registry, spec, streams, *, context):
    if type(spec) is GamePackage:
        return registry.inspect_package(spec.archive.codec_id, streams, spec.archive.config,
                                        context=context, version=spec.archive.version)
    return registry.inspect(spec.archive.codec_id, streams, spec.archive.config, version=spec.archive.version)


def _read_container(registry, spec, streams, index, key, output, *, context):
    if type(spec) is GamePackage:
        return registry.read_package_member(spec.archive.codec_id, streams, index, key, output,
                                            spec.archive.config, context=context, version=spec.archive.version)
    return registry.read_member(spec.archive.codec_id, streams, index, key, output,
                                spec.archive.config, version=spec.archive.version)


class _CheckedInput:
    """Keep the workspace job's explicit cancellation on every batch I/O call."""
    def __init__(self, source, cancel):
        self._source, self._cancel = source, cancel

    def read(self, amount=-1):
        _check(self._cancel)
        value = self._source.read(amount)
        _check(self._cancel)
        return value

    def seek(self, offset, whence=0):
        _check(self._cancel)
        value = self._source.seek(offset, whence)
        _check(self._cancel)
        return value

    def tell(self):
        _check(self._cancel)
        return self._source.tell()


def _read_container_members(registry, spec, streams, index, keys, consumer, before_member, *, context, cancel=None):
    """Use optional batches while preserving cancellation and legacy fallback."""
    if type(spec) is not GamePackage:
        checked = _CheckedInput(streams, cancel)
        return registry.read_members(spec.archive.codec_id, checked, index, keys, consumer,
                                     spec.archive.config, version=spec.archive.version,
                                     before_member=before_member)
    checked = {name: _CheckedInput(stream, cancel) for name, stream in streams.items()}
    return registry.read_package_members(spec.archive.codec_id, checked, index, keys, consumer,
                                         spec.archive.config, context=context, version=spec.archive.version,
                                         before_member=before_member)


def _verify_export_members(registry, spec, source, index, exported, rebuilt, changed,
                           stage, reserve_bytes, progress, cancel, *, context):
    """Verify every public member; retain bounded digest facts, not native bodies."""
    expected = {}
    kunado = None
    if (type(spec) is GamePackage and spec.archive.version == '1.0.0' and spec.archive.codec_id in {
            'vn_kirikiri:kunado-linked-native-display-name-package',
            'vn_kirikiri:kunado-zh-cn-stock-package', 'vn_kirikiri:kunado-zh-tw-stock-package'}):
        from .kunado_export_verify import Expectations
        kunado = Expectations(spec, index, changed, _CheckedInput(source[spec.name], cancel))
    if (spec.archive.codec_id, spec.archive.version) == (
            "vn_dal_segno_base_crm:mixed-shared-and-independent-archive", "1.0.0"):
        from .dal_segno_mixed_crm_verify import derived_members, native_expected
        dependent, replacement_bases = derived_members(spec, index, changed)
    else:
        dependent = {}
    def before_member(member):
        _check(cancel)
        _space(stage, member.size, reserve_bytes)
    def remember(member, raw):
        _check(cancel)
        if kunado is not None and kunado.projects(member.key):
            expected[member.key] = kunado.digest(member, raw)
            return
        expected[member.key] = (native_expected(member, raw, dependent, replacement_bases)
                                if member.key in dependent else (sha256(raw).hexdigest(), len(raw)))
    unchanged = tuple(member.key for member in index.members if member.key not in changed)
    _read_container_members(registry, spec, source, index, unchanged, remember, before_member, context=context, cancel=cancel)
    for key, path in changed.items():
        if kunado is not None and kunado.derived(key):
            _check(cancel)
            expected[key] = kunado.replacement(index.member(key), path)
        else:
            expected[key] = _file_digest(path, cancel)
    position = 0
    def verify(member, raw):
        nonlocal position
        _check(cancel)
        if expected.pop(member.key, None) != (sha256(raw).hexdigest(), len(raw)):
            raise GameAssetError("export_verify", "Rebuilt archive member failed byte verification", member.name)
        position += 1
        if position % 64 == 0 or position == len(index.members):
            _progress(progress, "verify_export", source_name=spec.name,
                      changed_members=len(changed), done=position, total=len(index.members))
    _read_container_members(registry, spec, exported, rebuilt, tuple(m.key for m in rebuilt.members),
                            verify, before_member, context=context, cancel=cancel)
    if expected or position != len(index.members):
        raise GameAssetError("export_verify", "Rebuilt archive verification did not close all members")


@contextmanager
def _original_streams(root, origins, spec):
    with ExitStack() as stack:
        streams = {item.name: stack.enter_context(_path(root, origins[item.name]['original_path']).open('rb'))
                   for item in source_files(spec)}
        yield streams if type(spec) is GamePackage else streams[spec.name]


@contextmanager
def _export_streams(root, spec, mode):
    with ExitStack() as stack:
        streams = {}
        for item in source_files(spec):
            target = _path(root, item.name)
            target.parent.mkdir(parents=True, exist_ok=True)
            streams[item.name] = stack.enter_context(target.open(mode))
        yield streams if type(spec) is GamePackage else streams[spec.name]


def validate_profile_context(profile, registry, context, *, selected_sources=None, import_kinds=None):
    """Pure language admission for a complete selected scope, before any I/O."""
    from .locale_admission import validate_source_locale
    selected = validate_source_locale(profile, context, selected_sources=selected_sources, import_kinds=import_kinds)
    validated = set()
    for source in selected:
        if type(source) is not GamePackage:
            continue
        reference = source.archive
        stamp = (reference.codec_id, reference.version,
                 json.dumps(configuration(reference.config), sort_keys=True, ensure_ascii=False,
                            allow_nan=False, separators=(',', ':')))
        if stamp not in validated:
            registry.validate_package_context(reference.codec_id, reference.config,
                                              context=context, version=reference.version)
            validated.add(stamp)


def inspect_sources(sources, profile, registry, *, context, selected_sources=None, import_kinds=None, cancel=None):
    """Read archive indexes only; do not extract, decode or create files."""
    context = native_context_from_dict(native_context_to_dict(context))
    kinds = selected_import_kinds(import_kinds)
    if type(profile) is not GameProfile or not isinstance(sources, Mapping):
        raise GameAssetError("profile", "A validated game profile and source stream mapping are required")
    declared = {item.name: item for item in profile_files(profile)}
    selected = tuple(declared) if selected_sources is None else tuple(selected_sources)
    if (not selected or len(set(selected)) != len(selected) or set(selected) - set(declared)
            or set(sources) - set(declared) or set(selected) - set(sources)):
        raise GameAssetError("sources", "Select available sources declared by the game profile")
    containers = selected_containers(profile, selected)
    validate_profile_context(profile, registry, context, selected_sources=selected, import_kinds=list(kinds))
    # Resolve every selected configuration before touching even the first stream.
    # A missing game variant must not be hidden by an empty archive or cached data.
    for spec in containers:
        validate = registry.validate_package_config if type(spec) is GamePackage else registry.validate_archive_config
        validate(spec.archive.codec_id, spec.archive.config, version=spec.archive.version)
        for rule in spec.rules:
            if rule.kind == "image" and rule.kind in kinds:
                registry.validate_image_config(rule.codec.codec_id, rule.codec.config, version=rule.codec.version)
    inspected, writable, image_codecs = [], True, {}
    archive_bytes, member_count = 0, 0
    sizes = {}
    for name in selected:
        _check(cancel)
        file, stream = declared[name], sources[name]
        sizes[name] = _size(stream)
        archive_bytes += sizes[name]
        if archive_bytes > MAX_ARCHIVE_BYTES:
            raise GameAssetError("limit", "Selected game archives exceed 16 GiB")
        if file.sha256 is not None:
            digest, _ = _copy(stream, _DigestSink(), cancel=cancel)
            if digest != file.sha256:
                raise GameAssetError("source_fingerprint", "Native file does not match the selected game edition", name)
    for source in containers:
        _check(cancel)
        codec = (registry.get_package_codec if type(source) is GamePackage else registry.get_archive_codec)(source.archive.codec_id, source.archive.version)
        writable = writable and codec.can_write
        inputs = {item.name: sources[item.name] for item in source_files(source)}
        index = _inspect_container(registry, source, inputs if type(source) is GamePackage else inputs[source.name],
                                   context=context)
        member_count += len(index.members)
        if member_count > MAX_ARCHIVE_MEMBERS:
            raise GameAssetError("limit", "Selected game archives exceed 100000 members")
        bindings = tuple((member, rule if rule is not None and rule.kind in kinds else None)
                         for member in index.members for rule in (_binding(member, source.rules),))
        for member, rule in bindings:
            if rule and rule.kind == "image":
                key = (rule.codec.codec_id, rule.codec.version)
                if key not in image_codecs:
                    image_codecs[key] = registry.get_image_codec(*key).can_write
                writable = writable and image_codecs[key]
            if rule and rule.kind in ("dialogue", "image"):
                maximum = MAX_IMAGE_BYTES if rule.kind == "image" else MAX_DOCUMENT_BYTES
                if member.size > maximum:
                    raise GameAssetError("limit", f"Editable native {rule.kind} member exceeds {maximum // 1024**2} MiB", member.name)
        files = tuple((item.name, sizes[item.name]) for item in source_files(source))
        inspected.append(InspectedSource(source.name, sum(size for _, size in files), index, bindings, files))
    return WorkspaceInspection(profile, tuple(inspected), writable, context, kinds)


def _no_links(path):
    for part in (path, *path.parents):
        if is_link_or_junction(part):
            raise GameAssetError("path", "Game workspaces cannot use symlinks or junctions")


def _root(path, *, new=False):
    candidate = Path(path).absolute()
    _no_links(candidate)
    if new:
        if candidate.exists() or not candidate.parent.is_dir():
            raise GameAssetError("destination", "Destination must be new and have an existing parent directory")
    elif not candidate.is_dir():
        raise GameAssetError("workspace", "Game workspace is unavailable")
    return candidate


def _path(root, relative):
    member_name(relative)
    candidate = root.joinpath(*relative.split("/"))
    _no_links(candidate)
    if not candidate.resolve().is_relative_to(root.resolve()):
        raise GameAssetError("path", "Workspace path escapes its managed directory")
    return candidate


def _space(path, needed, reserve):
    if type(reserve) is not int or reserve < 0 or reserve > MAX_ARCHIVE_BYTES:
        raise GameAssetError("limit", "Invalid disk reserve")
    if shutil.disk_usage(path).free < needed + reserve:
        raise GameAssetError("disk_space", "Not enough free disk space for the native game workspace")


def _copy(stream, output, *, cancel=None, maximum=MAX_ARCHIVE_BYTES):
    digest, count = sha256(), 0
    stream.seek(0)
    while True:
        _check(cancel)
        data = stream.read(_CHUNK)
        if type(data) is not bytes or len(data) > _CHUNK:
            raise GameAssetError("stream", "Native source did not return binary bytes")
        if not data:
            break
        count += len(data)
        if count > maximum:
            raise GameAssetError("limit", "Native source exceeds its size budget")
        output.write(data)
        digest.update(data)
    return digest.hexdigest(), count


def _stage_original(stream, target, file, sealed_inputs, cancel):
    """Reuse only an app-owned, immutable library snapshot on a local volume.

    The game itself, uploaded files and editable assets never enter this path.
    Keep the inputs name for replay. Always hash the staged bytes, even on a
    successful link. Unsupported filesystems retain the exclusive-copy path.
    """
    if os.name == 'nt' and sealed_inputs is not None and file.sha256 is not None:
        source = within(sealed_inputs, file.name)
        original = os.fstat(stream.fileno())
        if original.st_nlink == 1 and os.path.samestat(original, source.lstat()):
            try:
                os.link(source, target, follow_symlinks=False)
            except (OSError, NotImplementedError):
                pass
            else:
                _no_links(target)
                with target.open('rb') as linked:
                    current = os.fstat(linked.fileno())
                    if current.st_nlink != 2 or not os.path.samestat(original, current):
                        raise GameAssetError("source_changed", "Private native input changed", file.name)
                    return _copy(linked, _DigestSink(), cancel=cancel)
    with target.open("xb") as output:
        return _copy(stream, output, cancel=cancel)


def _file_digest(path, cancel=None):
    with path.open("rb") as stream:
        return _copy(stream, _DigestSink(), cancel=cancel)


class _DigestSink:
    def write(self, data):
        return len(data)


def _publish(stage, destination):
    _no_links(destination)
    if destination.exists():
        raise GameAssetError("destination", "Export/import destination already exists")
    os.rename(stage, destination)


def _format_pin(formats, reference):
    from scriptneko.formats import FormatError
    adapter = formats.get(reference.codec_id)
    actual = getattr(adapter, "version", None)
    if actual != reference.version:
        raise GameAssetError("version", "Pinned document codec version is unavailable", reference.codec_id)
    try:
        validate_configuration(adapter, reference.config)
    except FormatError as error:
        raise GameAssetError(error.diagnostic.code, error.diagnostic.message, error.diagnostic.location) from error
    return adapter


def _parse_document(formats, reference, raw, name, cancel=None):
    """Keep safe format diagnostics and the native member name in job receipts."""
    from scriptneko.formats import FormatError
    try:
        method = getattr(formats, "parse_cancellable", None)
        if cancel is not None and callable(method):
            return method(reference.codec_id, raw, configuration(reference.config), cancel)
        return formats.parse(reference.codec_id, raw, configuration(reference.config))
    except FormatError as error:
        raise _format_failure(error, name) from error


def _format_failure(error, name):
    diagnostic = error.diagnostic
    detail = (" at " + diagnostic.location[:200]) if diagnostic.location else ""
    return GameAssetError(diagnostic.code, name + detail + ": " + diagnostic.message[:1500], name)


def _render_document(formats, reference, document, translations, name, cancel=None):
    from scriptneko.formats import FormatError
    try:
        method = getattr(formats, "render_cancellable", None)
        if cancel is not None and callable(method):
            return method(document, translations, configuration(reference.config), cancel)
        return formats.render(document, translations, configuration(reference.config))
    except FormatError as error:
        raise _format_failure(error, name) from error


def _reference(ref):
    return {"codec_id": ref.codec_id, "version": ref.version, "config": configuration(ref.config)}


def profile_capabilities(profile, registry, formats, *, selected_sources=None, import_kinds=None):
    """Validate the installed pinned providers, without opening game archives."""
    from scriptneko.formats import FormatError
    kinds = selected_import_kinds(import_kinds)

    if type(profile) is not GameProfile:
        raise GameAssetError("profile", "A validated game profile is required")
    containers = selected_containers(profile, selected_sources)
    # Validators are pure preflight callbacks. Share their results only inside
    # this call: a later catalog/import must observe plugin disable or reload.
    resolved, validated = {}, set()

    def check(kind, reference):
        key = (kind, reference.codec_id, reference.version)
        if key not in resolved:
            if kind == "dialogue":
                adapter = formats.get(reference.codec_id)
                if getattr(adapter, "version", None) != reference.version:
                    raise GameAssetError(
                        "version",
                        "Pinned document codec version is unavailable",
                        reference.codec_id,
                    )
                writable = True
            else:
                getter = {
                    "archive": registry.get_archive_codec,
                    "package": registry.get_package_codec,
                    "image": registry.get_image_codec,
                }[kind]
                adapter = getter(reference.codec_id, reference.version)
                writable = adapter.can_write
            resolved[key] = adapter, writable
        adapter, writable = resolved[key]
        config_key = key + (
            json.dumps(
                configuration(reference.config),
                sort_keys=True,
                ensure_ascii=False,
                allow_nan=False,
                separators=(",", ":"),
            ),
        )
        if config_key not in validated:
            validate_configuration(adapter, reference.config)
            validated.add(config_key)
        return writable

    write = True
    try:
        for source in containers:
            write = (
                check(
                    "package" if type(source) is GamePackage else "archive",
                    source.archive,
                )
                and write
            )
            for rule in source.rules:
                if rule.kind not in kinds:
                    continue
                if rule.kind == "dialogue":
                    check("dialogue", rule.codec)
                elif rule.kind == "image":
                    write = check("image", rule.codec) and write
    except (GameAssetError, FormatError) as error:
        return {
            "read": False,
            "write": False,
            "reason": getattr(error, "code", None) or error.diagnostic.code,
        }
    return {"read": True, "write": write, "reason": None if write else "read_only"}


class _ImageWrites:
    """Keep one source pinned while its workers write distinct asset directories."""

    def __init__(self):
        self.lock = threading.Lock()
        self.source_lease = ExitStack()
        self.source = self.pin = None
        self.on_png = None

    def _pin_source(self, stage, source_id):
        # All pending workers drain before the next source is admitted.
        self.source_lease.close()
        self.source = self.pin = None
        source = _path(stage, "images/" + source_id)
        source.mkdir(parents=True, exist_ok=True)
        try:
            self.pin = self.source_lease.enter_context(pinned_child_directories(source))
        except GameLibraryPathError as error:
            if error.code != 'remote_path':
                raise
        self.source = source

    def create(self, stage, source_id, asset_id, lease):
        if not re.fullmatch('[0-9a-f]{16}', source_id) or not re.fullmatch('[0-9a-f]{32}', asset_id):
            raise GameAssetError("path", "Invalid generated image directory")
        if os.name == 'nt':
            try:
                if self.source is None or self.source.name != source_id:
                    self._pin_source(stage, source_id)
                if self.pin is not None:
                    (self.source / asset_id).mkdir()
                    return lease.enter_context(self.pin(asset_id)), True
            except GameLibraryPathError as error:
                raise GameAssetError("path", "Cannot pin native image directory") from error
        # Other platforms and unsupported volumes retain the full path checks.
        parent = _path(stage, "images/" + source_id + "/" + asset_id)
        parent.mkdir(parents=True, exist_ok=False)
        return parent, False


@contextmanager
def _image_workers(workers):
    """Wait for worker exit before stage removal, including failed/cancelled calls."""
    pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="game-image-decode")
    pending, stopped, writes = deque(), threading.Event(), _ImageWrites()
    try:
        yield pool, pending, stopped, writes
    finally:
        stopped.set()
        for _, _, future in pending:
            future.cancel()
        pool.shutdown(wait=True, cancel_futures=True)
        writes.source_lease.close()


class _ManifestBudget:
    """Account once per appended record, before publishing its editable files."""
    def __init__(self, manifest):
        self.bytes = len(self._encode(manifest))
        self.sources = self.assets = self.frames = 0
        self.pending_png_bytes = 0
        if self.bytes > _MANIFEST_LIMIT:
            raise GameAssetError("limit", "Native workspace manifest exceeds 64 MiB")

    @staticmethod
    def _encode(value):
        return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")

    def reserve(self, kind, value):
        count = getattr(self, kind)
        frames = len(value.get('frames', ())) if kind == 'assets' else 0
        size = len(self._encode(value)) + (1 if count else 0)
        if self.bytes + size > _MANIFEST_LIMIT:
            raise GameAssetError("limit", "Native workspace manifest exceeds 64 MiB")
        if kind == 'assets' and (count >= MAX_ARCHIVE_MEMBERS or self.frames + frames > _FRAME_LIMIT):
            raise GameAssetError("limit", "Native workspace exceeds 100000 assets or image frames")
        self.bytes += size
        self.frames += frames
        setattr(self, kind, count + 1)


class _DecodedFrames:
    """One import only. Keep immutable PNGs, never raw inputs or opaque codec state."""
    def __init__(self, limit):
        self.limit = min(256 * 1024**2, limit)
        self.bytes = 0
        self.lock = threading.Lock()
        self.pending = {}
        self.entries = OrderedDict()

    def get(self, key, decode):
        with self.lock:
            if key in self.entries:
                self.entries.move_to_end(key)
                return self.entries[key][1]
            future = self.pending.get(key)
            owner = future is None
            if owner:
                self.pending[key] = future = Future()
        if not owner:
            return future.result()
        try:
            frames = decode()
            size = len(key[1]) + 256 + sum(len(png) + 512 + len(name.encode('utf-8'))
                                           for name, png, *_ in frames)
            with self.lock:
                if size <= self.limit:
                    while self.bytes + size > self.limit or len(self.entries) >= 4096:
                        self.bytes -= self.entries.popitem(last=False)[1][0]
                    self.entries[key] = size, frames
                    self.bytes += size
            future.set_result(frames)
            return frames
        except BaseException as error:
            future.set_exception(error)
            raise
        finally:
            with self.lock:
                del self.pending[key]


def _import_image(registry, rule, raw, item, source_id, stage, reserve_bytes, cancel, stopped, writes, budget,
                  cache=None):
    def check():
        if stopped.is_set():
            raise GameAssetError("cancelled", "Game asset operation was cancelled")
        _check(cancel)

    def decode():
        document = registry.decode(rule.codec.codec_id, raw, rule.codec.config, version=rule.codec.version)
        return tuple((f.frame_id, f.png, f.width, f.height, sha256(f.png).hexdigest()) for f in document.frames)

    check()
    if cache is None:
        data = decode()
    else:
        # Even a hit needs the currently enabled, pinned provider. Only worker-safe
        # codecs enter this path. The full options distinguish projections of the same bytes.
        registry.get_image_codec(rule.codec.codec_id, rule.codec.version)
        data = cache.get((item['native_sha256'], _ManifestBudget._encode(item['codec'])), decode)
    directory = "images/" + source_id + "/" + item["asset_id"]
    frames = [{"frame_id": name,
               "image_path": directory + "/" + sha256(name.encode("utf-8")).hexdigest()[:16] + ".png",
               "png_sha256": digest, "width": width, "height": height}
              for name, _, width, height, digest in data]
    item["frames"] = frames
    # Admit the whole asset together. Every directory is new and host-named.
    # Exclusive creation rejects collisions, including pre-existing file links.
    check()
    size = sum(len(f[1]) for f in data)
    with ExitStack() as lease:
        with writes.lock:
            budget.reserve('assets', item)
            # Disk usage may not yet reflect the other workers' open files. Count
            # their full reservations until close, even for partially written PNGs.
            _space(stage, budget.pending_png_bytes + size, reserve_bytes)
            parent, pinned = writes.create(stage, source_id, item['asset_id'], lease)
            budget.pending_png_bytes += size
        try:
            for frame, description in zip(data, frames):
                check()
                if not pinned:
                    _no_links(parent)
                target = parent / description['image_path'].rsplit('/', 1)[1]
                with target.open('xb') as output:
                    output.write(frame[1])
        finally:
            with writes.lock:
                budget.pending_png_bytes -= size
    if writes.on_png is not None:
        for _, png, _, _, digest in data:
            check()
            writes.on_png(png, digest)
    return item


def create_workspace(sources, profile, destination, registry, formats, *, context, selected_sources=None, import_kinds=None,
                     progress=None, cancel=None, reserve_bytes=_RESERVE, project_document_names=False, _inspection=None,
                     _workers=_DECODE_WORKERS, _on_document=None, _cache_bytes=0, _on_png=None, _sealed_inputs=None):
    context = native_context_from_dict(native_context_to_dict(context))
    kinds = selected_import_kinds(import_kinds)
    destination = _root(destination, new=True)
    if selected_sources is not None:
        selected_sources = tuple(selected_sources)
    capabilities = profile_capabilities(profile, registry, formats, selected_sources=selected_sources, import_kinds=list(kinds))
    if not capabilities["read"]:
        raise GameAssetError(capabilities["reason"], "Pinned native codec version or configuration is unavailable")
    # Only the live project worker can hand off its just-completed inspection.
    # Reuse its index only after the copy verifies every pinned byte again.
    # On restart, or for unpinned sources, always inspect from the streams.
    inspection = _inspection
    if not (inspection is not None and inspection.profile == profile
            and inspection.native_context == context and inspection.import_kinds == kinds
            and selected_sources is not None and len(selected_sources) == len(sources)
            and set(selected_sources) == set(sources) == {n for s in inspection.sources for n, _ in s.files}
            and all(f.sha256 is not None for f in profile_files(profile) if f.name in sources)):
        inspection = inspect_sources(sources, profile, registry, context=context,
                                     selected_sources=selected_sources, import_kinds=list(kinds), cancel=cancel)
    declared = {source.name: source for source in profile.sources}
    # Archive originals plus native editable sources are the minimum admission.
    # PNG outputs are checked against remaining disk space as they are produced.
    needed = sum(s.size + sum(m.size for m, r in s.bindings if r and r.kind == "dialogue") for s in inspection.sources)
    _space(destination.parent, needed, reserve_bytes)
    stage = Path(tempfile.mkdtemp(prefix=".game-import-", dir=destination.parent))
    manifest = {"api_version": 2, "workspace_id": uuid.uuid4().hex, "profile": profile_to_dict(profile),
                "native_context": native_context_to_dict(context),
                "import_kinds": list(kinds),
                "native_export_supported": inspection.native_export_supported, "sources": [], "assets": []}
    try:
        budget = _ManifestBudget(manifest)
        total_assets = sum(1 for source in inspection.sources for _, rule in source.bindings
                           if rule and rule.kind in kinds)
        total_files = sum(len(source.files) for source in inspection.sources)
        # The app can opt into a larger pool on capable machines. The SDK
        # default and the aggregate raw-byte cap are independent of this.
        workers = max(1, min(8, _workers))
        cache = _DecodedFrames(_cache_bytes) if _cache_bytes > 0 else None
        with _image_workers(workers) as (pool, pending, stopped, writes):
            writes.on_png = _on_png
            raw_pending, parallel, origins = 0, {}, {}
            def completed(item, source):
                _progress(progress, "extract", source_name=source.name, member_name=item["member_name"],
                          completed=len(manifest["assets"]) - len(pending), total=total_assets)

            def consume(source):
                nonlocal raw_pending
                # Free capacity for another member as soon as any worker finishes.
                # Reserve manifest positions on submission to keep archive order.
                if not any(f.done() for _, _, f in pending):
                    wait([f for _, _, f in pending], return_when=FIRST_COMPLETED)
                ready = next(entry for entry in pending if entry[2].done())
                pending.remove(ready)
                size, slot, future = ready
                item = future.result()
                raw_pending -= size
                manifest["assets"][slot] = item
                completed(item, source)

            for source in inspection.sources:
                _check(cancel)
                spec = declared[source.name]
                source_sizes = dict(source.files)
                source_id = sha256(source.name.encode("utf-8")).hexdigest()[:16]
                for native_file in source_files(spec):
                    name = native_file.name
                    original_relative = "originals/" + sha256(name.encode("utf-8")).hexdigest()[:16] + ".bin"
                    original = _path(stage, original_relative)
                    original.parent.mkdir(parents=True, exist_ok=True)
                    _progress(progress, "copy_original", source_name=name, bytes=source_sizes[name],
                              done=len(manifest["sources"]), total=total_files)
                    original_hash, original_size = _stage_original(
                        sources[name], original, native_file, _sealed_inputs, cancel)
                    if original_size != source_sizes[name]:
                        raise GameAssetError("source_changed", "Native input changed during import", name)
                    if native_file.sha256 is not None and original_hash != native_file.sha256:
                        raise GameAssetError("source_fingerprint", "Native file does not match the selected game edition", name)
                    source_record = {"name": name, "original_path": original_relative,
                                     "sha256": original_hash, "size": original_size, "archive": _reference(spec.archive)}
                    budget.reserve('sources', source_record)
                    manifest["sources"].append(source_record)
                    origins[name] = source_record
                with _original_streams(stage, origins, spec) as stream:
                    if inspection is _inspection:
                        index = source.index
                    else:
                        index = _inspect_container(registry, spec, stream, context=context)
                        if [(m.key, m.name, m.size) for m in index.members] != [(m.key, m.name, m.size) for m in source.index.members]:
                            raise GameAssetError("source_changed", "Native container index changed during import", source.name)
                    selected = {}
                    for position, member in enumerate(index.members):
                        _check(cancel)
                        rule = _binding(member, spec.rules)
                        if rule is None or rule.kind not in kinds:
                            continue
                        concurrent = False
                        if rule.kind == "image":
                            pin = (rule.codec.codec_id, rule.codec.version)
                            if pin not in parallel:
                                parallel[pin] = registry.can_decode_parallel(*pin)
                            concurrent = parallel[pin]
                        selected[member.key] = (position, member, rule, concurrent)
                    def before_member(member):
                        _check(cancel)
                        _position, _member, _rule, concurrent = selected[member.key]
                        # Capacity is reserved before reading the next native
                        # member. No seekable archive stream reaches a worker.
                        # Permit one bounded lookahead per worker. The archive
                        # reader can prepare the next inputs while decoders run.
                        while pending and (not concurrent or len(pending) >= 2 * workers
                                           or raw_pending + member.size > _DECODE_RAW_BUDGET):
                            consume(source)
                    def receive(member, raw):
                        nonlocal raw_pending
                        _check(cancel)
                        position, _member, rule, concurrent = selected[member.key]
                        asset_id = sha256((source.name + "\x00" + member.key).encode("utf-8")).hexdigest()[:32]
                        item = {"asset_id": asset_id, "source_name": source.name, "member_key": member.key,
                                "member_name": member.name, "native_sha256": sha256(raw).hexdigest(),
                                "native_size": len(raw), "kind": rule.kind, "codec": _reference(rule.codec)}
                        if rule.kind == "dialogue":
                            document = _parse_document(formats, rule.codec, raw, member.name, cancel)
                            relative = _native_document_path(source_id, member.name, for_project=project_document_names)
                            item.update(document_path=relative, units=len(document.units))
                            budget.reserve('assets', item)
                            target = _path(stage, relative)
                            target.parent.mkdir(parents=True, exist_ok=True)
                            _space(stage, len(raw), reserve_bytes)
                            target.write_bytes(raw)
                            if _on_document is not None:
                                _on_document(relative, item['native_sha256'], rule.codec, document)
                                _check(cancel)
                        elif concurrent:
                            future = pool.submit(copy_context().run, _import_image, registry, rule, raw, item,
                                                 source_id, stage, reserve_bytes, cancel, stopped, writes, budget, cache)
                            pending.append((len(raw), len(manifest["assets"]), future))
                            manifest["assets"].append(None)
                            raw_pending += len(raw)
                            return
                        else:
                            item = _import_image(registry, rule, raw, item, source_id, stage, reserve_bytes, cancel, stopped, writes, budget)
                        manifest["assets"].append(item)
                        completed(item, source)
                    _read_container_members(registry, spec, stream, index, tuple(selected), receive,
                                            before_member, context=context, cancel=cancel)
                    while pending:
                        _check(cancel)
                        consume(source)
        encoded = json.dumps(manifest, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        if len(encoded) > _MANIFEST_LIMIT:
            raise GameAssetError("limit", "Native workspace manifest exceeds 64 MiB")
        _space(stage, len(encoded), reserve_bytes)
        _path(stage, "workspace.json").write_bytes(encoded)
        _check(cancel)
        _publish(stage, destination)
        _progress(progress, "complete", assets=len(manifest["assets"]))
        return WorkspaceResult(destination, manifest)
    except BaseException:
        if stage.exists():
            shutil.rmtree(stage)
        raise


def _read_manifest(root):
    path = _path(root, "workspace.json")
    if not path.is_file() or path.stat().st_size > _MANIFEST_LIMIT:
        raise GameAssetError("workspace", "Native workspace manifest is missing or exceeds limits")
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise GameAssetError("workspace", "Duplicate workspace manifest property")
            result[key] = value
        return result
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=pairs,
                              parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    except (ValueError, UnicodeError, RecursionError) as error:
        raise GameAssetError("workspace", "Invalid native workspace manifest") from error
    return validate_workspace_manifest(manifest)


def validate_workspace_manifest(manifest):
    """Pure validation for host project packages; executes no native plugin code."""
    if (type(manifest) is not dict or type(manifest.get("api_version")) is not int or manifest.get("api_version") != 2
            or set(manifest) - {"import_kinds"} != {"api_version", "workspace_id", "profile", "native_export_supported", "sources", "assets", "native_context"}
            or type(manifest["sources"]) is not list or not 1 <= len(manifest["sources"]) <= MAX_GAME_SOURCES
            or type(manifest["assets"]) is not list or len(manifest["assets"]) > MAX_ARCHIVE_MEMBERS
            or type(manifest["native_export_supported"]) is not bool
            or type(manifest["workspace_id"]) is not str or re.fullmatch(r"[a-f0-9]{32}", manifest["workspace_id"]) is None):
        raise GameAssetError("workspace", "Invalid native workspace manifest structure")
    # Historical API 2 workspaces predate kind selection and cover both kinds.
    # Keep their stored bytes unchanged; missing assets cannot narrow that scope.
    kinds = validate_import_kinds(manifest['import_kinds']) if 'import_kinds' in manifest else ALL_IMPORT_KINDS
    native_context_from_dict(manifest['native_context'])
    profile = profile_from_dict(manifest["profile"])
    declared = {item.name: (item, spec) for spec in profile.sources for item in source_files(spec)}
    source_names, source_paths, asset_ids, asset_members, editable_paths = set(), set(), set(), set(), set()
    def digest(value):
        return type(value) is str and re.fullmatch(r"[a-f0-9]{64}", value) is not None
    def number(value, limit):
        return type(value) is int and 0 <= value <= limit
    for source in manifest["sources"]:
        if (type(source) is not dict or set(source) != {"name", "original_path", "sha256", "size", "archive"}
                or type(source.get("name")) is not str or source["name"] not in declared
                or source["name"] in source_names or not digest(source["sha256"])
                or not number(source["size"], MAX_ARCHIVE_BYTES) or not source["size"]
                or source["archive"] != _reference(declared[source["name"]][1].archive)):
            raise GameAssetError("workspace", "Invalid native source lineage")
        expected_path = "originals/" + sha256(source["name"].encode("utf-8")).hexdigest()[:16] + ".bin"
        if source["original_path"] != expected_path or source["original_path"] in source_paths:
            raise GameAssetError("workspace", "Invalid original archive path")
        if declared[source["name"]][0].sha256 is not None and source["sha256"] != declared[source["name"]][0].sha256:
            raise GameAssetError("source_fingerprint", "Original archive conflicts with its game edition")
        source_names.add(source["name"])
        source_paths.add(source["original_path"])
    if sum(source['size'] for source in manifest['sources']) > MAX_ARCHIVE_BYTES:
        raise GameAssetError("limit", "Selected game archives exceed 16 GiB")
    containers = {spec.name: spec for spec in selected_containers(profile, source_names)}
    frame_count = 0
    for asset in manifest["assets"]:
        common = {"asset_id", "source_name", "member_key", "member_name", "native_sha256", "native_size", "kind", "codec"}
        if type(asset) is not dict or asset.get("kind") not in kinds:
            raise GameAssetError("workspace", "Invalid native asset lineage")
        native_limit = MAX_IMAGE_BYTES if asset["kind"] == "image" else MAX_DOCUMENT_BYTES
        expected_fields = common | ({"document_path", "units"} if asset["kind"] == "dialogue" else {"frames"})
        if (set(asset) != expected_fields or type(asset["source_name"]) is not str or asset["source_name"] not in containers
                or type(asset["member_key"]) is not str or not asset["member_key"] or len(asset["member_key"]) > 200
                or not digest(asset["native_sha256"]) or not number(asset["native_size"], native_limit)):
            raise GameAssetError("workspace", "Invalid native asset properties")
        member_name(asset["member_name"])
        expected_id = sha256((asset["source_name"] + "\x00" + asset["member_key"]).encode("utf-8")).hexdigest()[:32]
        if asset["asset_id"] != expected_id or expected_id in asset_ids or (asset["source_name"], asset["member_key"]) in asset_members:
            raise GameAssetError("workspace", "Duplicate or invalid asset identity")
        rules = containers[asset["source_name"]].rules
        matches = [r for r in rules if r.kind != "passthrough" and _rule_matches(asset["member_name"], r)]
        if len(matches) != 1 or matches[0].kind != asset["kind"] or asset["codec"] != _reference(matches[0].codec):
            raise GameAssetError("workspace", "Asset conflicts with pinned recipe")
        asset_ids.add(expected_id)
        asset_members.add((asset["source_name"], asset["member_key"]))
        source_id = sha256(asset["source_name"].encode("utf-8")).hexdigest()[:16]
        if asset["kind"] == "dialogue":
            name = asset["member_name"]
            path = asset["document_path"]
            if (path not in (_native_document_path(source_id, name), _native_document_path(source_id, name, for_project=True))
                    or path in editable_paths or not number(asset["units"], 100000)):
                raise GameAssetError("workspace", "Invalid document lineage")
            editable_paths.add(path)
        else:
            if type(asset["frames"]) is not list or not 1 <= len(asset["frames"]) <= 4096:
                raise GameAssetError("workspace", "Invalid image frame lineage")
            frame_count += len(asset['frames'])
            if frame_count > _FRAME_LIMIT:
                raise GameAssetError("limit", "Native workspace exceeds 100000 image frames")
            pixels = 0
            frame_ids = set()
            for frame in asset["frames"]:
                if (type(frame) is not dict or set(frame) != {"frame_id", "image_path", "png_sha256", "width", "height"}
                        or type(frame["frame_id"]) is not str or not frame["frame_id"] or len(frame["frame_id"]) > 200
                        or frame["frame_id"] in frame_ids or not digest(frame["png_sha256"])
                        or any(not number(frame[d], 8192) or not frame[d] for d in ("width", "height"))
                        or frame["width"] * frame["height"] > 16000000):
                    raise GameAssetError("workspace", "Invalid image frame properties")
                pixels += frame['width'] * frame['height']
                if pixels > MAX_DOCUMENT_PIXELS:
                    raise GameAssetError("limit", f"Decoded image frames exceed {MAX_DOCUMENT_PIXELS // 1000000} million pixels")
                expected_path = "images/" + source_id + "/" + expected_id + "/" + sha256(frame["frame_id"].encode("utf-8")).hexdigest()[:16] + ".png"
                if frame["image_path"] != expected_path or expected_path in editable_paths:
                    raise GameAssetError("workspace", "Duplicate or invalid image path")
                editable_paths.add(expected_path)
                frame_ids.add(frame["frame_id"])
    return manifest, profile


def load_workspace(workspace):
    """Read canonical lineage, without decoding or exposing archive paths to plugins."""
    root = _root(workspace)
    manifest, _ = _read_manifest(root)
    return WorkspaceResult(root, manifest)


def _preflight(root, manifest, profile, registry, formats, cancel, progress=None):
    """Validate every baseline and pin before allocating export output."""
    capabilities = profile_capabilities(profile, registry, formats,
                                        selected_sources=(s["name"] for s in manifest["sources"]),
                                        import_kinds=manifest.get('import_kinds', list(ALL_IMPORT_KINDS)))
    if not capabilities["read"] or not capabilities["write"]:
        raise GameAssetError(capabilities["reason"], "Pinned native codec version or configuration is unavailable for export")
    validate_profile_context(profile, registry, native_context_from_dict(manifest['native_context']),
                             selected_sources=(s['name'] for s in manifest['sources']),
                             import_kinds=manifest.get('import_kinds', list(ALL_IMPORT_KINDS)))
    for completed, source in enumerate(manifest["sources"]):
        _check(cancel)
        _progress(progress, "verify_original", source_name=source["name"],
                  done=completed, total=len(manifest["sources"]))
        path = _path(root, source["original_path"])
        if not path.is_file() or _file_digest(path, cancel) != (source["sha256"], source["size"]):
            raise GameAssetError("original_changed", "Immutable native archive baseline was modified", source["name"])


def inspect_workspace(workspace, registry, formats, *, cancel=None, progress=None):
    """Check all original hashes and version pins before starting an export job."""
    result = load_workspace(workspace)
    profile = profile_from_dict(result.manifest["profile"])
    _preflight(result.root, result.manifest, profile, registry, formats, cancel, progress)
    return {"profile_id": profile.profile_id, "profile_version": profile.version,
            "native_context": native_context_to_dict(result.native_context),
            "sources": [{"name": s["name"], "size": s["size"], "sha256": s["sha256"]} for s in result.manifest["sources"]],
            "assets": len(result.manifest["assets"]), "native_export_supported": result.manifest["native_export_supported"]}


def _replacement(value, maximum):
    if type(value) is bytes:
        data = value
    elif isinstance(value, (str, Path)):
        path = Path(value).absolute()
        _no_links(path)
        if not path.is_file() or path.stat().st_size > maximum:
            raise GameAssetError("limit", "Replacement file is unavailable or exceeds limits")
        with path.open("rb") as stream:
            data = stream.read(maximum + 1)
    else:
        raise GameAssetError("replacement", "Replacement must be bytes or a host-managed file path")
    if not 0 < len(data) <= maximum:
        raise GameAssetError("limit", "Replacement exceeds its size limit")
    return data


def _member_bytes(registry, spec, source, index, key, *, context):
    output = io.BytesIO()
    _read_container(registry, spec, source, index, key, output, context=context)
    return output.getvalue()


def _member_digest(registry, spec, source, index, key, directory, cancel, *, context):
    with tempfile.SpooledTemporaryFile(max_size=2 * 1024**2, mode="w+b", dir=directory) as output:
        _read_container(registry, spec, source, index, key, output, context=context)
        return _copy(output, _DigestSink(), maximum=MAX_MEMBER_BYTES, cancel=cancel)


def _rgba(png):
    from PIL import Image
    try:
        with Image.open(io.BytesIO(png)) as image:
            if image.format != "PNG" or getattr(image, "n_frames", 1) != 1:
                raise GameAssetError("image", "Replacement must be a single PNG frame")
            image.load()
            return image.convert("RGBA").tobytes()
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        if isinstance(error, GameAssetError):
            raise
        raise GameAssetError("image", "Replacement PNG cannot be decoded safely") from error


def _pixels(png):
    return sha256(_rgba(png)).digest()


def _matches_recompressed_bc3(before, wanted, after, width, height, cancel):
    if not len(before) == len(wanted) == len(after) == width * height * 4:
        return False
    for y in range(0, height, 4):
        _check(cancel)
        for x in range(0, width, 4):
            spans = [slice(4 * (row * width + x), 4 * (row * width + min(x+4, width)))
                     for row in range(y, min(y+4, height))]
            if all(after[span] == wanted[span] for span in spans):
                continue
            requested = b"".join(wanted[span] for span in spans)
            original = b"".join(before[span] for span in spans)
            actual = b"".join(after[span] for span in spans)
            requested_error = sum((a-b)**2 for a, b in zip(actual, requested, strict=True))
            original_error = sum((a-b)**2 for a, b in zip(original, requested, strict=True))
            if requested_error >= original_error:
                return False
    return True

def export_workspace(workspace, destination, registry, formats, *, document_replacements=None,
                     image_replacements=None, image_preparations=None, empty_unit_keys=None, progress=None, cancel=None, reserve_bytes=_RESERVE):
    root, destination = _root(workspace), _root(destination, new=True)
    manifest, profile = _read_manifest(root)
    context = native_context_from_dict(manifest['native_context'])
    if not manifest["native_export_supported"]:
        raise GameAssetError("read_only", "This workspace has no complete native export support")
    document_replacements = {} if document_replacements is None else document_replacements
    image_replacements = {} if image_replacements is None else image_replacements
    empty_unit_keys = {} if empty_unit_keys is None else empty_unit_keys
    if (not isinstance(document_replacements, Mapping) or not isinstance(image_replacements, Mapping)
            or not isinstance(empty_unit_keys, Mapping)):
        raise GameAssetError("replacement", "Native export replacements must be mappings")
    if (set(empty_unit_keys) - set(document_replacements)
            or any(type(keys) not in (list, tuple) or len(keys) > 100000
                   or any(type(key) is not str for key in keys) or len(set(keys)) != len(keys)
                   for keys in empty_unit_keys.values())):
        raise GameAssetError("document_identity", "Empty unit evidence must refer to exact replaced document keys")
    assets = manifest["assets"]
    documents = {a["document_path"]: a for a in assets if a["kind"] == "dialogue"}
    images = {f["image_path"]: (a, f) for a in assets if a["kind"] == "image" for f in a["frames"]}
    if set(document_replacements) - set(documents) or set(image_replacements) - set(images):
        raise GameAssetError("unknown_replacement", "Export replacement is absent from workspace lineage")
    image_preparations = {} if image_preparations is None else image_preparations
    if (type(image_preparations) is not dict
            or set(image_preparations)-{images[path][0]["asset_id"] for path in image_replacements}):
        raise GameAssetError("image_preview_frame", "Prepared image belongs to no selected native asset")
    origins = {source["name"]: source for source in manifest["sources"]}
    containers = selected_containers(profile, origins)
    _preflight(root, manifest, profile, registry, formats, cancel, progress)
    _space(destination.parent, sum(s["size"] for s in manifest["sources"]), reserve_bytes)
    stage = Path(tempfile.mkdtemp(prefix=".game-export-", dir=destination.parent))
    spool = Path(tempfile.mkdtemp(prefix=".game-replacements-", dir=destination.parent))
    result = {"api_version": 2, "native_context": native_context_to_dict(context),
              "profile": manifest["profile"], "sources": []}
    try:
        for completed, spec in enumerate(containers):
            _check(cancel)
            name = spec.name
            _progress(progress, "prepare_export", source_name=name, done=completed, total=len(containers))
            with _original_streams(root, origins, spec) as source:
                index = _inspect_container(registry, spec, source, context=context)
                members = {member.key: member for member in index.members}
                changed, streams = {}, {}
                def changed_member(key, raw, asset_id):
                    _space(stage, len(raw), reserve_bytes)
                    path = spool / asset_id
                    path.write_bytes(raw)
                    changed[key] = path
                # Prepare one native member at a time through the existing
                # optional batch contract. Packages can verify/decompress their
                # source set once rather than once for each replaced asset.
                # Every asset still receives its original lineage/hash checks.
                def prepare_asset(asset, member, rule, raw, selected):
                    if asset["kind"] == "dialogue":
                        format_adapter = _format_pin(formats, rule.codec)
                        if sha256(raw).hexdigest() != asset["native_sha256"]:
                            raise GameAssetError("workspace", "Asset source hash mismatch")
                        baseline = _parse_document(formats, rule.codec, raw, member.name, cancel)
                        replacement = _replacement(document_replacements[asset["document_path"]], MAX_DOCUMENT_BYTES)
                        edited = _parse_document(formats, rule.codec, replacement, member.name, cancel)
                        allowed_empty = set(empty_unit_keys.get(asset["document_path"], ()))
                        before_keys, after_keys = {u.key for u in baseline.units}, {u.key for u in edited.units}
                        linked_cast = ((profile.profile_id, profile.version) in (('profile_bustafellows_localization:windows-1494470-en-cast-table-v5', '1.5.0'), ('profile_bustafellows_localization:windows-1494470-en-cast-sprites-and-media-v6', '1.6.0'), ('profile_bustafellows_localization:windows-1494470-en-priority-mp4-v7', '1.7.0'), ('profile_bustafellows_localization:windows-1494470-en-static-phone-v9', '1.9.0'))
                                       and (rule.codec.codec_id, rule.codec.version) == ('vn_uniscript:bustafellows-story-and-cast-names', '1.0.0')
                                       and spec.name == 'BUSTAFELLOWS_Data/StreamingAssets/sk_ep0_text_2.bytes' and member.name == 'text.utxt')
                        name_box_profile = ((profile.profile_id, profile.version) in (
                            ('profile_nightshade_localization:en-native-literal-name-boxes', '1.3.8'),
                            ('profile_nightshade_localization:ja-native-literal-name-boxes', '1.3.8'),
                            ('profile_nightshade_localization:en-native-literal-name-boxes-and-warning-graphics', '1.3.9'),
                            ('profile_nightshade_localization:ja-native-literal-name-boxes-and-warning-graphics', '1.3.9'))
                            and (rule.codec.codec_id, rule.codec.version) == (
                                'vn_circus_crx:nightshade-mes-literal-name-boxes', '1.0.0')
                            and spec.name == member.name and spec.name.startswith('AdvData/MES/'))
                        display_roles = {f'line-{u.key[9:]}' for u in baseline.units
                                         if name_box_profile and u.key.startswith('name-box-')}
                        missing = before_keys - after_keys
                        identity = lambda unit: (unit.key, None if linked_cast or unit.key in display_roles
                                                 else unit.speaker, unit.gender)
                        if (allowed_empty - before_keys or missing - allowed_empty or after_keys - before_keys
                                or [identity(u) for u in baseline.units if u.key not in missing]
                                != [identity(u) for u in edited.units]
                                or any((u.target if u.target is not None else u.source) != ""
                                       for u in edited.units if u.key in allowed_empty)):
                            raise GameAssetError("document_identity", "Replacement changed native document unit identities")
                        # These exact formats admit only text-unit edits. Never
                        # trust an arbitrary native replacement merely because
                        # its selected unit identities still parse: reconstruct
                        # it from the original via the pinned format writer.
                        if (rule.codec.codec_id, rule.codec.version) == ('vn_unity_container:csv-column', '1.1.0'):
                            if any(unit.target is not None for unit in baseline.units + edited.units):
                                raise GameAssetError('document_identity', 'CSV selected-column units cannot have targets')
                            after = {unit.key: unit.source for unit in edited.units}
                            changes = {unit.key: after.get(unit.key, '') for unit in baseline.units
                                       if after.get(unit.key, '') != unit.source}
                            canonical = _render_document(formats, rule.codec, baseline, changes, member.name, cancel)
                            if type(canonical) is not bytes:
                                raise GameAssetError('document_integrity', 'Format writer did not produce native bytes', member.name)
                            if canonical != replacement:
                                raise GameAssetError('document_integrity', 'Replacement changed native data outside selected CSV text units', member.name)
                        if linked_cast or name_box_profile or (rule.codec.codec_id, rule.codec.version) in {
                                ('vn_mgscript_guard:source', '1.0.0'), ('vn_luca:script', '1.0.0'),
                                ('vn_bgi:scenario1', '1.0.0'),
                                ('vn_softpal:sv20-dialogue', '1.0.0'),
                                ('vn_nexas:literal-messages', '1.0.0'),
                                ('vn_nexas:controlled-literal-messages', '1.0.0'),
                                ('vn_fvp_plain:hcb-paired', '1.0.0'),
                                ('vn_fvp_plain:hcb-native-message', '1.0.0'),
                                ('vn_unity_container:tina-adv-book', '1.0.0'),
                                ('vn_unity_container:tina-complete-adv-book', '1.0.0'),
                                ('vn_unity_container:tina-english-context', '1.0.0'),
                                ('vn_unity_container:opus-localization-english-literals', '1.0.0'),
                                ('vn_unity_container:corpse-factory-literal-runs', '1.0.0'),
                                ('vn_unity_container:please-happy-native-script-literals', '1.0.0'),
                                ('vn_unity_container:please-happy-managed-text', '1.0.0'),
                                ('vn_unity_container:please-happy-initial-ui-text', '1.0.0'),
                                ('vn_unity_container:unbound-i2-english-literal-runs', '1.0.0'),
                                ('vn_unity_container:unbound-native-initial-ui-literals', '1.0.0'),
                                ('vn_gamemaker_red_strings:native-ute-literal-runs', '1.0.0'),
                                ('vn_gamemaker_red_strings:cached-dialogue-and-choices', '1.0.0'),
                                ('vn_gamemaker_red_strings:raw-dialogue-and-choices', '1.0.0'),
                                ('vn_gamemaker_red_strings:strg-display-literal-runs', '1.0.0'),
                                ('vn_gamemaker_red_strings:testing-layout-ini-captions', '1.0.0'),
                                ('vn_gamemaker_red_strings:source-name-display-aliases', '1.0.0'),
                                ('vn_gamemaker_red_strings:name-protected-linked-table', '1.0.0'),
                                ('vn_gamemaker_red_strings:raw-name-control-speakers', '1.0.0'),
                                ('vn_hunex_pc:hese-dialogue', '1.0.0'),
                                ('vn_nosleep_msgpack:somnium2-character-ids', '1.0.0'),
                                ('vn_somnium2_typed:somnium2-character-ids', '1.0.0'),
                                ('vn_somnium2_typed:typed-speaker-text', '1.0.0'),
                                ('vn_somnium2_typed:scene-choice-text', '1.0.0'),
                                ('vn_somnium2_typed:metadata-labels', '1.0.0'),
                                ('vn_hunex_pc:hese-ui-tables', '1.0.0'),
                                ('vn_hunex_pc:hese-name-entry-labels', '1.0.0'),
                                ('vn_narcissu_native:complete-script-literals', '1.0.0'),
                                ('vn_narcissu_native:complete-script-literals', '1.1.0'),
                                ('vn_narcissu_native:complete-script-literals', '1.1.1'),
                                ('vn_narcissu_native:timed-subtitle-literals', '1.0.0'),
                                ('vn_narcissu_native:timed-subtitle-literals', '1.0.1'),
                                ('vn_psychedelica_database:qualified-text-v4', '1.0.0'),
                                ('vn_psychedelica_database:qualified-text-v7', '1.0.0'),
                                ('vn_drv3:stx', '1.0.0'),
                                ('vn_drv3:wrd-inline-text', '1.0.0'),
                                ('vn_circus_crx:nightshade-mes-choices', '1.0.0'),
                                ('vn_circus_crx:nightshade-mes-menu', '1.0.0'),
                                ('vn_circus_crx:dal-segno-source-ui-and-choices', '1.0.0'),
                                ('vn_gamemaker_red_strings:native-linked-table-literal-runs', '1.0.0'),
                                ('vn_unity_container:corpse-factory-default-ui-literals', '1.0.0'),
                                ('vn_unity_container:corpse-factory-ui-initial-text-literals', '1.0.0'),
                                ('vn_kirikiri:seabed-en-story-titles', '1.0.0'),
                                ('vn_kirikiri:seabed-kag-textasset', '1.0.0'),
                                ('vn_tyrano_electron:ks', '1.0.0'),
                                ('vn_tyrano_electron:ks-native-lines', '1.0.0'),
                                ('vn_tyrano_electron:ks-native-english-ui', '1.0.0'),
                                ('vn_tyrano_electron:ks-terminal-else-english-ui', '1.0.0'),
                                ('vn_nknoevl:dialogue', '1.0.0'),
                                ('vn_nknoevl_extra:scene-plus', '1.0.0'),
                                ('vn_nknoevl_extra:localizations-xml', '1.0.0'),
                                ('vn_nknoevl_extra:message-box', '1.0.0'),
                                ('vn_nknoevl_extra:gallery-page-label', '1.0.0'),
                                ('vn_gamemaker_red_strings:preformat-literal-runs', '1.0.0'),
                                ('vn_unity_container:letter-xml-dialogue', '1.0.0'),
                                ('vn_unity_container:letter-native-text', '1.0.0'),
                                ('vn_mgscript:interface', '1.0.0'),
                                ('vn_zachtronics_text:eliza-ui-lookup', '1.0.0'),
                                ('vn_uniscript:bustafellows-telop', '1.0.0'),
                                ('vn_unity_container:grasshopper-message-json', '1.0.0'),
                                ('vn_unity_container:silver-case-chapter-text-json', '1.0.0'),
                                ('vn_unity_container:grasshopper-quiz-json', '1.0.0'),
                                ('vn_unity_container:silver-case-contact-json', '1.0.0'),
                                ('vn_unity_container:silver-case-ui-text', '1.0.0'),
                                ('vn_until_then_mail:message-database', '1.0.0'),
                                ('vn_until_then_social:feed', '1.0.0'),
                                ('vn_until_then_social:feed-with-choices', '1.0.0'),
                                ('vn_until_then_social:short-threads', '1.0.0'),
                                ('vn_until_then_social:stable-feed-authors-and-names', '1.0.0'),
                                ('vn_inkcpp:until-then-roster', '1.0.0'),
                                ('vn_inkcpp:until-then-fragments', '1.0.0'),
                                ('vn_inkcpp:until-then-typed-lines', '1.0.0'),
                                ('vn_inkcpp:until-then-selector-lines', '1.0.0'),
                                ('vn_inkcpp:until-then-context-lines', '1.0.0')}:
                            permits_explicit_clear = rule.codec.codec_id in {
                                'vn_tyrano_electron:ks', 'vn_tyrano_electron:ks-native-lines',
                                'vn_tyrano_electron:ks-native-english-ui',
                                'vn_kirikiri:seabed-kag-textasset', 'vn_kirikiri:seabed-en-story-titles'}
                            if ((not permits_explicit_clear and (missing or allowed_empty))
                                    or any(unit.target is not None for unit in baseline.units + edited.units)):
                                raise GameAssetError('document_identity', 'This format requires all selected units to remain present')
                            if permits_explicit_clear:
                                after = {unit.key: unit.source for unit in edited.units}
                                changes = {unit.key: after.get(unit.key, '') for unit in baseline.units
                                           if after.get(unit.key, '') != unit.source}
                            else:
                                changes = {old.key: new.source for old, new in zip(baseline.units, edited.units, strict=True)
                                           if old.source != new.source}
                            canonical = _render_document(formats, rule.codec, baseline, changes, member.name, cancel)
                            if type(canonical) is not bytes:
                                raise GameAssetError('document_integrity', 'Format writer did not produce native bytes', member.name)
                            if canonical != replacement:
                                raise GameAssetError('document_integrity', 'Replacement changed native data outside selected literals', member.name)
                        if (rule.codec.codec_id, rule.codec.version) in {
                                ('vn_kirikiri:kag', '1.0.0'), ('vn_tyrano_electron:ks', '1.0.0'),
                                ('vn_kirikiri:chrono-jotter-anonymous-kag', '1.0.0'),
                                ('vn_kirikiri:chrono-jotter-direct-ui', '1.0.0'),
                                ('vn_kirikiri:seven-days-en-choice-literals', '1.0.0'),
                                ('vn_ponscripter:plain-caret-literals', '1.0.0'),
                                ('vn_gamemaker:va11-txt', '1.0.0')}:
                            if any(unit.target is not None for unit in baseline.units + edited.units):
                                raise GameAssetError('document_identity', 'Scenario selected units cannot have targets')
                            after = {unit.key: unit.source for unit in edited.units}
                            changes = {unit.key: after.get(unit.key, '') for unit in baseline.units
                                       if after.get(unit.key, '') != unit.source}
                            canonical = _render_document(formats, rule.codec, baseline, changes, member.name, cancel)
                            if type(canonical) is not bytes:
                                raise GameAssetError('document_integrity', 'Format writer did not produce native bytes', member.name)
                            if canonical != replacement:
                                raise GameAssetError('document_integrity', 'Replacement changed native data outside selected scenario text units', member.name)
                        if (rule.codec.codec_id, rule.codec.version) in {
                                ('vn_renpy_container:rpyc', '1.0.0'),
                                ('vn_renpy_container:rpyc-editable', '1.0.0'),
                                ('vn_renpy_container:sona-krkr-dialogue', '1.0.0'),
                                ('vn_renpy_container:rpyc-large-isolated', '1.0.0'),
                                ('vn_renpy_container:sekimeiya-tips-speaker-names', '1.0.0'),
                                ('vn_renpy_container:sekimeiya-story-speaker-names', '1.0.0'),
                                ('vn_renpy_container:kindred-native-speakers', '1.0.0'),
                                ('vn_renpy_container:arcade-named-story-ui', '1.0.0'),
                                ('vn_renpy_container:arcade-continuation-speaker', '1.0.0'),
                                ('vn_renpy_container:arcade-named-image-text', '1.0.0'),
                                ('vn_renpy_container:highway-blossoms-authored-ui', '1.0.0'),
                                ('vn_renpy_container:starnova-source-names', '1.0.0'),
                                ('vn_renpy_container:fault-one-local-character-labels', '1.0.0'),
                                ('vn_renpy_container:fault-two-local-character-labels', '1.0.0'),
                                ('vn_renpy_container:fault-two-local-actor-ui', '1.0.0'),
                                ('vn_renpy_container:everlasting-locale-actor', '1.0.0'),
                                ('vn_renpy_container:shinrai-local-character-labels', '1.0.0'),
                                ('vn_renpy_container:sound-drop-local-character-labels', '1.0.0'),
                                ('vn_renpy_container:fault-one-local-actor-ui', '1.0.0'),
                                ('vn_renpy_container:fatal-twelve-authored-speakers', '1.0.0'),
                                ('vn_renpy_container:sona-encyclopedia-body', '1.0.0'),
                                ('vn_renpy_container:analogue-terminal-output', '1.0.0'),
                                ('vn_renpy_container:cinderella-source-continuations', '1.0.0'),
                                ('vn_renpy_container:distant-localized-save-screens', '1.0.0'),
                                ('vn_renpy_container:rpyc-display-text', '1.0.0')}:
                            if any(u.target is not None for u in baseline.units + edited.units):
                                raise GameAssetError('document_identity', 'RPYC units cannot have targets')
                            updated = {unit.key: unit.source for unit in edited.units}
                            changes = {unit.key: updated.get(unit.key, '') for unit in baseline.units
                                       if updated.get(unit.key, '') != unit.source}
                            canonical = _render_document(formats, rule.codec, baseline, changes, member.name, cancel)
                            if type(canonical) is not bytes:
                                raise GameAssetError('document_integrity', 'RPYC writer did not produce native bytes', member.name)
                            if canonical != replacement:
                                # Empty TranslateString.new and an explicit fill
                                # with its old lookup project to the same text.
                                # Only this pinned codec may prove that exact
                                # otherwise-invisible change from canonical bytes.
                                if (rule.codec.codec_id, rule.codec.version) not in {
                                    ('vn_renpy_container:rpyc-display-text', '1.0.0'),
                                    ('vn_renpy_container:fatal-twelve-authored-speakers', '1.0.0'),
                                }:
                                    raise GameAssetError('document_integrity', 'RPYC replacement differs from original-based rendering', member.name)
                                validate = getattr(format_adapter, 'validate_native_replacement', None)
                                if not callable(validate):
                                    raise GameAssetError('document_integrity', 'RPYC replacement cannot be verified by this format version', member.name)
                                from scriptneko.formats import FormatError
                                try:
                                    verdict = validate(replacement, canonical, configuration(rule.codec.config))
                                except FormatError as error:
                                    raise _format_failure(error, member.name) from error
                                if verdict is not None:
                                    raise GameAssetError('contract', 'RPYC replacement validator must return None', member.name)
                        if (rule.codec.codec_id, rule.codec.version) in {
                                ('vn_unity_wee_xml:rows', '1.0.0'),
                                ('vn_unity_wee_xml:hd-locale-rows', '1.0.0'),
                                ('vn_unity_wee_xml:hd-numeric-percent-rows', '1.0.0'),
                                ('vn_unity_wee_xml:hd-native-display-text', '1.0.0'),
                                ('vn_unity_wee_xml:scene-option-label', '1.0.0'),
                                ('vn_hakuoki_fixed_controls:dialogue', '2.0.0'),
                                ('vn_hakuoki_system_text:english', '1.0.0'),
                                ('vn_unity_tina_context:rows', '1.0.0'),
                                ('vn_letter_sqlite:rows', '1.0.0'),
                                ('vn_letter_sqlite:protected-ui', '1.0.0'),
                                ('vn_nosleep_msgpack:text', '0.1.0'),
                                ('vn_renpy_container:ddlc-poemwords', '1.0.0'),
                                ('vn_renpy_container:ddlc-plain-notes', '1.0.0'),
                                ('vn_zero_escape_cfsi:english-ui-mo', '1.0.0'),
                                ('vn_gamemaker_red_strings:percent-table', '1.0.0')}:
                            if missing or allowed_empty or any(u.target is not None for u in baseline.units + edited.units):
                                raise GameAssetError('document_identity', 'This format requires all selected text units to remain present')
                            changes = {old.key: new.source for old, new in zip(baseline.units, edited.units, strict=True)
                                       if old.source != new.source}
                            canonical = _render_document(formats, rule.codec, baseline, changes, member.name, cancel)
                            if type(canonical) is not bytes:
                                raise GameAssetError('document_integrity', 'Format writer did not produce native bytes', member.name)
                            if canonical != replacement:
                                if rule.codec.codec_id not in {'vn_letter_sqlite:rows', 'vn_letter_sqlite:protected-ui'}:
                                    raise GameAssetError('document_integrity', 'Replacement changed native data outside selected text units', member.name)
                                validate = getattr(format_adapter, 'validate_native_replacement', None)
                                if not callable(validate):
                                    raise GameAssetError('document_integrity', 'SQLite replacement differs and cannot be verified by this format version', member.name)
                                from scriptneko.formats import FormatError
                                try:
                                    verdict = validate(replacement, canonical, configuration(rule.codec.config))
                                except FormatError as error:
                                    raise _format_failure(error, member.name) from error
                                if verdict is not None:
                                    raise GameAssetError('contract', 'SQLite replacement validator must return None', member.name)
                                # Accept alternate physical SQLite layouts only
                                # after logical equivalence, and publish the
                                # host-generated original-based bytes.
                                replacement = canonical
                        if replacement != raw:
                            changed_member(member.key, replacement, asset["asset_id"])
                    elif asset["kind"] == "image":
                        if selected:
                            if sha256(raw).hexdigest() != asset["native_sha256"]:
                                raise GameAssetError("workspace", "Asset source hash mismatch")
                            document = registry.decode(rule.codec.codec_id, raw, rule.codec.config, version=rule.codec.version)
                            replacements = {key: _replacement(value, 32 * 1024**2) for key, value in selected.items()}
                            restore_preparation = image_preparations.get(asset["asset_id"])
                            if restore_preparation is None:
                                replacement = registry.encode(document, replacements, rule.codec.config, version=rule.codec.version)
                            else:
                                from .native_preview_receipts import replay
                                replacement = replay(restore_preparation(), asset=asset, context=context, config=rule.codec.config,
                                    document=document, previews=replacements,
                                    encode=lambda doc, values: registry.encode(doc, values, rule.codec.config, version=rule.codec.version),
                                    decode=lambda native: registry.decode(rule.codec.codec_id, native, rule.codec.config, version=rule.codec.version))
                            verified = registry.decode(rule.codec.codec_id, replacement, rule.codec.config, version=rule.codec.version)
                            if [(f.frame_id, f.width, f.height) for f in document.frames] != [(f.frame_id, f.width, f.height) for f in verified.frames]:
                                raise GameAssetError("image_identity", "Image codec changed native frame identities")
                            for before, after in zip(document.frames, verified.frames):
                                wanted = replacements.get(before.frame_id, before.png)
                                if _pixels(after.png) == _pixels(wanted):
                                    continue
                                # This registered 4x4 block format permits quantization only
                                # where the replacement changed pixels and error improves.
                                if (before.frame_id in replacements
                                        and (rule.codec.codec_id, rule.codec.version)
                                        == ("vn_mages_container:dds-bc3-recompress", "1.0.0")
                                        and _matches_recompressed_bc3(_rgba(before.png), _rgba(wanted), _rgba(after.png),
                                                                      before.width, before.height, cancel)):
                                    continue
                                raise GameAssetError("image_verify", "Encoded image does not preserve selected or unchanged frame pixels")
                            if replacement != raw:
                                changed_member(member.key, replacement, asset["asset_id"])
                pending = {}
                for asset in (a for a in assets if a["source_name"] == name):
                    member = members.get(asset["member_key"])
                    if member is None or member.name != asset["member_name"] or member.size != asset["native_size"]:
                        raise GameAssetError("workspace", "Asset lineage conflicts with its original member")
                    rule = _binding(member, spec.rules)
                    if rule is None or rule.kind != asset["kind"] or _reference(rule.codec) != asset["codec"]:
                        raise GameAssetError("workspace", "Asset codec conflicts with its pinned profile")
                    selected = ({f["frame_id"]: image_replacements[f["image_path"]]
                                 for f in asset["frames"] if f["image_path"] in image_replacements}
                                if asset["kind"] == "image" else {})
                    if ((asset["kind"] == "dialogue" and asset["document_path"] in document_replacements)
                            or selected):
                        if member.key in pending:
                            raise GameAssetError("workspace", "Multiple assets share one native member")
                        pending[member.key] = (asset, member, rule, selected)
                text_only = None
                if (pending and not image_replacements and not image_preparations
                        and type(spec) is GamePackage and spec.archive.codec_id == 'vn_natsume:native'):
                    from .natsume_text_export import text_export
                    text_only = text_export(profile, spec, origins, index, pending)
                inputs, active = (text_only.select(source), text_only.index) if text_only else (source, index)
                if pending:
                    def prepare_member(member, raw):
                        asset, original_member, rule, selected = pending[member.key]
                        _check(cancel)
                        if len(raw) != original_member.size:
                            raise GameAssetError("workspace", "Native member read differs from its pinned extent")
                        prepare_asset(asset, original_member, rule, raw, selected)
                    _read_container_members(registry, spec, inputs, active, tuple(pending),
                                            prepare_member, lambda _key: _check(cancel),
                                            context=context, cancel=cancel)
                try:
                    if changed:
                        streams = {key: path.open("rb") for key, path in changed.items()}
                        with _export_streams(stage, spec, "xb") as output:
                            method = registry.rebuild_package if type(spec) is GamePackage else registry.rebuild
                            if text_only:
                                text_only.copy_unchanged(source, output, _copy, lambda: _check(cancel),
                                    lambda done, total: _progress(progress, 'prepare_export', source_name=name,
                                                                  done=done, total=total))
                                output = text_only.select(output)
                            method(spec.archive.codec_id, inputs, active, streams, output,
                                   spec.archive.config, version=spec.archive.version,
                                   **({'context': context} if type(spec) is GamePackage else {}))
                        _progress(progress, "verify_export", source_name=name,
                                  changed_members=len(changed), done=0, total=len(active.members))
                        with _export_streams(stage, spec, "rb") as exported:
                            rebuilt = _inspect_container(registry, spec, exported, context=context)
                            if [(m.key, m.name) for m in index.members] != [(m.key, m.name) for m in rebuilt.members]:
                                raise GameAssetError("export_verify", "Rebuilt archive changed member identities")
                            if text_only:
                                rebuilt = text_only.verify(inputs, rebuilt, changed)
                                exported = text_only.select(exported)
                            _verify_export_members(registry, spec, inputs, active, exported, rebuilt, changed,
                                stage, reserve_bytes, progress, cancel, context=context)
                    else:
                        with _export_streams(stage, spec, "xb") as output:
                            if type(spec) is GamePackage:
                                for file in source_files(spec):
                                    _copy(source[file.name], output[file.name], cancel=cancel)
                            else:
                                _copy(source, output, cancel=cancel)
                    for file in source_files(spec):
                        digest, size = _file_digest(_path(stage, file.name), cancel)
                        if text_only:
                            text_only.verify_file(file.name, digest)
                        # A no-change export must be byte-identical. The explicit
                        # raw-texture package also promises to copy its resS
                        # sidecars unchanged, even when an image is edited.
                        preserved = (not changed or
                            type(spec) is GamePackage
                            and spec.archive.codec_id in ('vn_unity_container:serialized-textures', 'vn_unity_wee_mixed:serialized-group')
                            and spec.archive.version == '1.0.0'
                            and file.name in spec.archive.config['resource_files'])
                        if preserved and (digest, size) != (origins[file.name]['sha256'], origins[file.name]['size']):
                            raise GameAssetError('export_verify', 'Unchanged native output differs from the pinned source', file.name)
                        result["sources"].append({"name": file.name, "sha256": digest, "size": size,
                                                  "changed_members": len(changed)})
                    if sum(item['size'] for item in result['sources']) > MAX_ARCHIVE_BYTES:
                        raise GameAssetError('limit', 'Native export outputs exceed 16 GiB')
                finally:
                    for stream in streams.values():
                        stream.close()
        shutil.rmtree(spool)
        _check(cancel)
        # Revalidate the complete pinned originals after the entire rebuild.
        # Do not invoke progress observers between the last checks and publish.
        _preflight(root, manifest, profile, registry, formats, cancel)
        for item in result['sources']:
            if _file_digest(_path(stage, item['name']), cancel) != (item['sha256'], item['size']):
                raise GameAssetError('export_verify', 'Staged native output changed before publication', item['name'])
        _publish(stage, destination)
        _progress(progress, "complete", sources=len(result["sources"]))
        return WorkspaceResult(destination, result)
    except BaseException:
        if spool.exists():
            shutil.rmtree(spool)
        if stage.exists():
            shutil.rmtree(stage)
        raise
