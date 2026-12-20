"""Strict portable ZIP/JSON codecs, bounded equally for readers and writers."""
from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
from pathlib import Path
import stat
import shutil
import unicodedata
import zipfile

from scriptneko.paths import components, within


FORMAT_VERSION = 4


class PackageError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


@dataclass(frozen=True)
class PackageLimits:
    max_files: int = 100000
    max_bytes: int = 16 * 1024 * 1024 * 1024
    max_compressed_bytes: int = 16 * 1024 * 1024 * 1024
    max_pending_bytes: int = 64 * 1024 * 1024 * 1024
    min_free_bytes: int = 128 * 1024 * 1024
    max_manifest_bytes: int = 32 * 1024 * 1024
    max_central_directory_bytes: int = 128 * 1024 * 1024
    max_path_bytes: int = 1024
    max_path_depth: int = 64
    max_path_prefix_bytes: int = 128 * 1024 * 1024
    max_data_bytes: int = 256 * 1024 * 1024
    max_json_line_bytes: int = 16 * 1024 * 1024
    max_rows: int = 1_000_000
    max_depth: int = 64


def safe_path(value):
    try:
        if not isinstance(value, str) or '\\' in value:
            raise ValueError()
        value.encode('utf-8', 'strict')
        components(value)
    except (ValueError, UnicodeError) as error:
        raise PackageError('invalid', 'Invalid package path') from error
    return value


def folded_path(value):
    return unicodedata.normalize('NFC', safe_path(value)).casefold()


def strict_json(raw, *, maximum=16 * 1024 * 1024, depth=64):
    if len(raw) > maximum:
        raise PackageError('too_large', 'JSON exceeds package limits')

    def pairs(values):
        result = {}
        for key, value in values:
            if key in result:
                raise PackageError('invalid', 'Duplicate JSON property')
            result[key] = value
        return result

    def constant(_):
        raise PackageError('invalid', 'Non-finite JSON number')

    try:
        value = json.loads(raw.decode('utf-8', 'strict'), object_pairs_hook=pairs,
                           parse_constant=constant)
        check_json(value, depth=depth)
        return value
    except (UnicodeError, ValueError, RecursionError) as error:
        if isinstance(error, PackageError):
            raise
        raise PackageError('invalid', 'Invalid Unicode JSON') from error


def check_json(value, *, depth=64):
    if depth < 0:
        raise PackageError('invalid', 'JSON nesting exceeds package limits')
    if value is None or type(value) in (bool, int):
        return
    if type(value) is float:
        if not math.isfinite(value):
            raise PackageError('invalid', 'Non-finite JSON number')
        return
    if isinstance(value, str):
        try:
            value.encode('utf-8', 'strict')
        except UnicodeError as error:
            raise PackageError('invalid', 'Invalid Unicode text') from error
        return
    if isinstance(value, (list, dict)):
        if isinstance(value, dict):
            if any(not isinstance(key, str) for key in value):
                raise PackageError('invalid', 'JSON object keys must be text')
            for key in value:
                check_json(key, depth=depth - 1)
        for item in value.values() if isinstance(value, dict) else value:
            check_json(item, depth=depth - 1)
        return
    raise PackageError('invalid', 'Unsupported JSON value')


def json_bytes(value, *, pretty=False):
    check_json(value)
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                       indent=2 if pretty else None,
                       separators=None if pretty else (',', ':')) + '\n').encode('utf-8')


@dataclass
class CapturedPackage:
    directory: Path
    manifest: dict


@dataclass(frozen=True)
class ExportedPackage:
    path: Path
    digest: str
    manifest: dict


@dataclass
class ValidatedPackage:
    path: Path
    digest: str
    manifest: dict
    metadata: dict
    participants: list
    recipes: dict
    extensions: list
    sections: dict
    ai_history: list = field(default_factory=list)
    extension_contexts: list = field(default_factory=list)
    native_game_assets: dict | None = None

    @property
    def files(self):
        return self.manifest['files']

    @property
    def staging_bytes(self):
        """Bound the restored footprint, including content-address aliases.

        Each database BLOB field is restored separately, even when multiple
        portraits or attachments share one content-addressed ZIP member. The
        graphics store contributes once per blob row, not once per version.
        Original archives are deduplicated in the ZIP, while the workspace
        restores one immutable source per declared archive name. Scenarios also
        have a workspace baseline in addition to their ordinary project file.
        """
        from .schema import SECTIONS
        total = sum(item['size'] for item in self.files.values())
        total -= sum(item['size'] for item in self.files.values() if item['kind'] == 'blob')
        total += sum(self.files[row[field]['asset']]['size']
                     for section in SECTIONS for row in self.sections.get(section.table, ())
                     for field in section.blob_fields if row[field] is not None)
        if self.native_game_assets is None:
            return total
        workspace = self.native_game_assets['workspace']
        total -= sum(item['size'] for item in self.files.values() if item['kind'] == 'native')
        total += sum(source['size'] for source in workspace['sources'])
        total += sum(asset['native_size'] for asset in workspace['assets'] if asset['kind'] == 'dialogue')
        return total

    def summary(self):
        native = self.native_game_assets
        native_summary = None
        if native is not None:
            profile = native['workspace']['profile']
            native_summary = dict(profile_id=profile['profile_id'], profile_version=profile['version'],
                                  sources=len(native['workspace']['sources']),
                                  bytes=sum(source['size'] for source in native['workspace']['sources']))
        return dict(format='scriptneko-project', version=FORMAT_VERSION, digest=self.digest,
                    project={key: self.metadata.get(key, '') for key in ('name', 'source_locale', 'target_locale', 'engine', 'status', 'prompt_mode')},
                    source=self.manifest['source'],
                    counts={name: len(rows) for name, rows in self.sections.items()},
                    character_count=len(self.metadata['_configuration']['characters']),
                    glossary_counts={pair: dict(terms=len(value['terms']), conflicts=len(value['conflicts']))
                                     for pair, value in self.metadata['_glossaries']['pairs'].items()},
                    participants=[dict(id=value['id'], label=value['label']) for value in self.participants],
                    recipes=[{key: value[key] for key in ('name', 'template_type', 'file_extension', 'schema_version')}
                             for value in self.recipes.values()],
                    extensions=[{key: value[key] for key in ('plugin_id', 'plugin_version', 'data_version')}
                                for value in self.extensions],
                    warnings=(['Plugin data requires explicit apply after import'] if self.extensions else []),
                    files=sum(item['kind'] in ('project', 'attachment') for item in self.files.values()),
                    bytes=sum(item['size'] for item in self.files.values()),
                    ai_history=len(self.ai_history), options=self.manifest['options'], native_game_assets=native_summary)


@dataclass(frozen=True)
class StageResult:
    project: Path
    attachments: Path
    snapshot: dict
    native: Path | None = None


@dataclass(frozen=True)
class ImportResult:
    id_maps: dict
    metadata: dict
    counts: dict
    participants: dict = field(default_factory=dict)
    extension_contexts: dict = field(default_factory=dict)
    native: dict | None = None


class ZipPaths:
    """One bounded canonical spelling policy for ZIP readers and writers."""

    def __init__(self, limits):
        self.limits = limits
        self.seen, self.spellings, self.prefix_bytes = set(), {}, 0

    def add(self, name):
        safe_path(name)
        parts = name.split('/')
        if len(name.encode('utf-8')) > self.limits.max_path_bytes or len(parts) > self.limits.max_path_depth:
            raise PackageError('too_large', 'Package path exceeds byte or depth limits')
        canonical = folded_path(name)
        if canonical in self.seen:
            raise PackageError('invalid', 'Duplicate package path')
        if canonical in self.spellings:
            raise PackageError('invalid', 'Conflicting package paths')
        prefix = ''
        for index, part in enumerate(parts):
            prefix = part if index == 0 else prefix + '/' + part
            key = canonical if index == len(parts) - 1 else folded_path(prefix)
            if index < len(parts) - 1 and key in self.seen:
                raise PackageError('invalid', 'Conflicting package paths')
            spelling = self.spellings.get(key)
            if spelling is not None:
                if spelling != prefix:
                    raise PackageError('invalid', 'Ambiguous package path spelling')
                continue
            size = len(prefix.encode('utf-8')) + len(key.encode('utf-8'))
            if (len(self.spellings) + 1 > self.limits.max_files * 2
                    or self.prefix_bytes + size > self.limits.max_path_prefix_bytes):
                raise PackageError('too_large', 'Package path index exceeds metadata limits')
            self.spellings[key] = prefix
            self.prefix_bytes += size
        self.seen.add(canonical)


def zip_inventory(archive, path, limits):
    if Path(path).stat().st_size > limits.max_compressed_bytes:
        raise PackageError('too_large', 'Compressed package exceeds limits')
    infos = archive.infolist()
    if (len(infos) > limits.max_files or
            sum(info.file_size for info in infos) > limits.max_bytes or
            sum(info.compress_size for info in infos) > limits.max_compressed_bytes):
        raise PackageError('too_large', 'Expanded package exceeds limits')
    names = ZipPaths(limits)
    for info in infos:
        name = safe_path(info.filename)
        mode = info.external_attr >> 16
        if (info.is_dir() or info.flag_bits & 1 or stat.S_ISLNK(mode) or
                stat.S_IFMT(mode) not in (0, stat.S_IFREG) or
                info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
            raise PackageError('invalid', 'Package links, directories, encryption or compression are unsupported')
        names.add(name)
    return {info.filename: info for info in infos}


def read_checked(archive, info, descriptor, *, maximum=None, capture=True):
    size, digest = 0, sha256()
    result = bytearray() if capture else None
    if info.file_size != descriptor['size']:
        raise PackageError('invalid', 'Package file size mismatch')
    with archive.open(info) as stream:
        while chunk := stream.read(64 * 1024):
            size += len(chunk)
            if size > descriptor['size'] or maximum is not None and size > maximum:
                raise PackageError('too_large', 'Package member exceeds limits')
            digest.update(chunk)
            if result is not None:
                result.extend(chunk)
    if size != descriptor['size'] or digest.hexdigest() != descriptor['sha256']:
        raise PackageError('invalid', 'Package file checksum mismatch')
    return bytes(result) if result is not None else None


def tree_snapshot(root):
    """Journal-compatible exact byte inventory; rejects links before traversal."""
    root = Path(root)
    result = {}
    for parent, directories, files in root.walk(follow_symlinks=False):
        for name in directories + files:
            path = parent / name
            if path.is_symlink() or hasattr(path, 'is_junction') and path.is_junction():
                raise PackageError('invalid', 'Linked files cannot be packaged')
            key = path.relative_to(root).as_posix()
            safe_path(key)
            if path.is_dir():
                result[key] = ['directory']
            elif path.is_file():
                result[key] = ['file', path.stat().st_size, file_digest(path)]
            else:
                raise PackageError('invalid', 'Only regular files can be packaged')
    return result


def file_digest(path):
    digest = sha256()
    with Path(path).open('rb') as stream:
        while chunk := stream.read(64 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def write_member(directory, name, raw, files, kind='data', **details):
    safe_path(name)
    target = within(directory, name)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    files[name] = dict(size=len(raw), sha256=sha256(raw).hexdigest(), kind=kind, **details)


def write_stream_member(directory, name, source, files, *, size, digest, limits, kind, **details):
    """Freeze large native/game files with bounded buffers and exact evidence."""
    safe_path(name)
    target = within(directory, name)
    target.parent.mkdir(parents=True, exist_ok=True)
    if (type(size) is not int or size < 0 or size + sum(item['size'] for item in files.values()) > limits.max_bytes
            or len(files) + 2 > limits.max_files):
        raise PackageError('too_large', 'Package file exceeds aggregate limits')
    total, actual = 0, sha256()
    with target.open('xb') as output:
        while chunk := source.read(1024 * 1024):
            total += len(chunk)
            if total > size or shutil.disk_usage(directory).free < len(chunk) + limits.min_free_bytes:
                raise PackageError('too_large', 'Package file changed or snapshot disk space is exhausted')
            actual.update(chunk)
            output.write(chunk)
    if total != size or actual.hexdigest() != digest:
        raise PackageError('conflict', 'Source file changed while capturing package')
    files[name] = dict(size=total, sha256=digest, kind=kind, **details)


def extract_stream_member(archive, info, descriptor, destination, *, maximum, reserve_bytes=128 * 1024**2):
    """Publish a checked archive member to private staging without large allocation."""
    if info.file_size != descriptor['size'] or not 0 <= info.file_size <= maximum:
        raise PackageError('too_large', 'Package member exceeds extraction limits')
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    total, digest = 0, sha256()
    with archive.open(info) as source, destination.open('xb') as output:
        while chunk := source.read(1024 * 1024):
            total += len(chunk)
            if total > descriptor['size']:
                raise PackageError('too_large', 'Package member exceeds its declared size')
            if shutil.disk_usage(destination.parent).free < len(chunk) + reserve_bytes:
                raise PackageError('too_large', 'Project package staging disk space is exhausted')
            digest.update(chunk)
            output.write(chunk)
    if total != descriptor['size'] or digest.hexdigest() != descriptor['sha256']:
        raise PackageError('invalid', 'Package file checksum mismatch')
