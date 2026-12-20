"""Bounded ZIP and loose-file staging with one recoverable publication boundary."""

from contextlib import contextmanager, nullcontext
import hashlib
import json
import stat
import tempfile
import unicodedata
import zipfile
import zlib
from pathlib import Path
from scriptneko.paths import within
from scriptneko.languages import is_project_metadata
from scriptneko.services.projects import ProjectError
from scriptneko.text import unicode_text
from .project_import_recovery import ImportPublication
from .storage_filesystem import filesystem_name, is_exfat


SOURCE_EXTENSIONS = frozenset({
    ".xml", ".json", ".xliff", ".csv", ".xlsx", ".xls", ".ods", ".txt", ".sc",
})
GRAPHIC_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg"})


def source_kind(path):
    if path.suffix.lower() in SOURCE_EXTENSIONS:
        return "dialogue"
    if path.suffix.lower() in GRAPHIC_EXTENSIONS:
        return "image"
    return None


def source_path(value):
    """One portable POSIX spelling, independent of the uploader's filesystem."""
    if (not unicode_text(value) or not value
            or "\\" in value or any(ord(char) < 32 or char in '<>:"|?*' for char in value)):
        raise ProjectError("invalid", "Invalid portable source path")
    value = unicodedata.normalize("NFC", value)
    parts = value.split("/")
    if (len(value) > 1024 or len(parts) > 32
            or any(len(part.encode("utf-16-le")) // 2 > 255 for part in parts)):
        raise ProjectError("invalid", "Source path exceeds import limits")
    # within() additionally rejects absolute paths, traversal, reserved names,
    # trailing spaces/dots, linked ancestors and invalid Unicode scalar values.
    return value


def path_targets(content, names):
    """Reject aliases before creating files, including aliases of parent folders."""
    targets, seen, spellings = [], set(), {}
    for name in names:
        name = source_path(name)
        target = within(content, name)
        parts = target.relative_to(content).parts
        canonical = "/".join(parts).casefold()
        if canonical in seen:
            raise ProjectError("invalid", "Duplicate source path")
        seen.add(canonical)
        for length in range(1, len(parts) + 1):
            spelling = "/".join(parts[:length])
            key = spelling.casefold()
            if spellings.setdefault(key, spelling) != spelling:
                raise ProjectError("invalid", "Ambiguous source path casing")
        targets.append((target, canonical))
    return targets


class StagedArchive:
    def __init__(self, root, content, digest, files, snapshot, graphics=()):
        self.root, self.content = root, content
        self.digest, self.files = digest, files
        self.snapshot = snapshot
        self.graphics = list(graphics)
        self.publication = None
        self.recovered = False

    def prepare(self, folder, receipt):
        publication = ImportPublication(self.root, folder, receipt)
        self.recovered = publication.prepare(self.content, expected=self.snapshot)
        self.publication = publication

    def publish(self, folder):
        if self.publication is None or self.publication.folder != folder:
            raise RuntimeError('Prepare the publication intent before publishing')
        target = within(self.root, folder)
        if self.recovered:
            # Ownership and exact bytes were checked under the same writer lock.
            return
        if any(
            child.name.casefold() == folder.casefold() for child in self.root.iterdir()
        ):
            raise ProjectError(
                "conflict", "Project directory already exists; no files were replaced"
            )
        # Never merge an archive into a pre-existing directory.
        self.content.rename(target)

    def keep(self):
        if self.publication:
            self.publication.forget()

    def acknowledge(self, folder, receipt):
        ImportPublication(self.root, folder, receipt).acknowledge()


class ProjectArchives:
    def __init__(self, root, *, max_files=5000, max_bytes=512 * 1024 * 1024,
                 max_file_bytes=64 * 1024 * 1024):
        self.root = Path(root)
        self.max_files, self.max_bytes = max_files, max_bytes
        self.max_file_bytes = max_file_bytes

    def validate_filesystem(self):
        if any(is_exfat(filesystem_name(path)) for path in (self.root, self.root.parent)):
            raise ProjectError('unsupported_filesystem',
                'Project data on exFAT is not supported. Choose NTFS, ext4 or another supported filesystem.')

    @contextmanager
    def stage_files(self, files, *, import_kinds=("dialogue", "image")):
        """Store inert supported files; caller supplies bounded (path, stream) pairs.

        A canonical content receipt makes retries independent of multipart order.
        Original source bytes remain unchanged and are never interpreted here.
        """
        if not isinstance(files, (list, tuple)) or not files:
            raise ProjectError("invalid", "Select a nonempty file collection")
        if len(files) > self.max_files:
            raise ProjectError("too_large", "File collection exceeds import limits")
        if any(not isinstance(item, (list, tuple)) or len(item) != 2 for item in files):
            raise ProjectError("invalid", "Expected source paths and streams")
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="project-import-", dir=self.root.parent) as temporary:
                content = Path(temporary) / "content"
                content.mkdir()
                targets = path_targets(content, [path for path, _ in files])
                kinds = {key for _, key in targets}
                for target, key in targets:
                    if source_kind(target) is None:
                        raise ProjectError("invalid", "Unsupported loose source file type")
                    parts = key.split("/")
                    if any("/".join(parts[:n]) in kinds for n in range(1, len(parts))):
                        raise ProjectError("invalid", "Conflicting source paths")
                written, found, graphics, snapshot, receipt = 0, [], [], {}, []
                for (_, source), (target, _) in zip(files, targets, strict=True):
                    kind = source_kind(target)
                    selected = kind in import_kinds or is_project_metadata(target.name)
                    if selected:
                        target.parent.mkdir(parents=True, exist_ok=True)
                    digest, size = hashlib.sha256(), 0
                    with target.open("xb") if selected else nullcontext() as output:
                        while chunk := source.read(64 * 1024):
                            size += len(chunk)
                            written += len(chunk)
                            if size > self.max_file_bytes or written > self.max_bytes:
                                raise ProjectError("too_large", "File collection exceeds import limits")
                            digest.update(chunk)
                            if output is not None:
                                output.write(chunk)
                    parts = target.relative_to(content).parts
                    key = "/".join(parts)
                    receipt.append([key, size, digest.hexdigest()])
                    if not selected:
                        continue
                    for length in range(1, len(parts)):
                        snapshot["/".join(parts[:length])] = ["directory"]
                    snapshot[key] = ["file", size, digest.hexdigest()]
                    if not is_project_metadata(target.name):
                        (graphics if kind == "image" else found).append(key)
                encoded = json.dumps(sorted(receipt), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                digest = hashlib.sha256(b"scriptneko-project-files-v1\0" + encoded).hexdigest()
                yield StagedArchive(self.root, content, digest, sorted(found), snapshot, sorted(graphics))
        except ValueError as error:
            if isinstance(error, ProjectError):
                raise
            raise ProjectError("invalid", "Invalid source path") from error
        except OSError as error:
            raise ProjectError("unavailable", "Project import storage unavailable") from error

    @contextmanager
    def stage(self, stream, *, import_kinds=("dialogue", "image")):
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(
                prefix="project-import-", dir=self.root.parent
            ) as temporary:
                directory = Path(temporary)
                archive_path = directory / "upload.zip"
                digest, size = hashlib.sha256(), 0
                with archive_path.open("wb") as output:
                    while chunk := stream.read(64 * 1024):
                        size += len(chunk)
                        if size > self.max_bytes:
                            raise ProjectError("too_large", "ZIP exceeds import limits")
                        digest.update(chunk)
                        output.write(chunk)
                content = directory / "content"
                content.mkdir()
                files, snapshot, graphics = self.extract(archive_path, content, import_kinds=import_kinds)
                # A published directory is never deleted on an exception: the
                # database commit may already have succeeded. Retry uses its intent.
                yield StagedArchive(self.root, content, digest.hexdigest(), files, snapshot, graphics)
        except (zipfile.BadZipFile, zlib.error, NotImplementedError, EOFError) as error:
            raise ProjectError(
                "invalid", "Invalid or unsupported ZIP archive"
            ) from error
        except ValueError as error:
            if isinstance(error, ProjectError):
                raise
            raise ProjectError("invalid", "Invalid archive path") from error
        except OSError as error:
            raise ProjectError(
                "unavailable", "Project import storage unavailable"
            ) from error

    def extract(self, archive_path, content, *, import_kinds=("dialogue", "image")):
        with zipfile.ZipFile(archive_path) as archive:
            entries = archive.infolist()
            if (
                len(entries) > self.max_files
                or sum(entry.file_size for entry in entries) > self.max_bytes
            ):
                raise ProjectError("too_large", "ZIP exceeds import limits")
            targets, kinds = [], {}
            paths = path_targets(content, [entry.filename.rstrip("/") for entry in entries])
            for entry, (target, canonical) in zip(entries, paths, strict=True):
                mode = entry.external_attr >> 16
                allowed_mode = stat.S_IFDIR if entry.is_dir() else stat.S_IFREG
                if (stat.S_IFMT(mode) not in (0, allowed_mode) or entry.flag_bits & 1
                        or entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                    raise ProjectError(
                        "invalid", "ZIP requires regular files, directories and STORE or DEFLATE compression"
                    )
                kinds[canonical] = entry.is_dir()
                targets.append((entry, target, canonical))
            for _, _, canonical in targets:
                parts = canonical.split("/")
                if any(
                    kinds.get("/".join(parts[:n])) is False
                    for n in range(1, len(parts))
                ):
                    raise ProjectError("invalid", "Conflicting ZIP paths")
            written, found, graphics, snapshot = 0, [], [], {}
            for entry, target, _ in targets:
                kind = source_kind(target)
                if (not entry.is_dir() and kind is not None and kind not in import_kinds
                        and not is_project_metadata(target.name)):
                    continue
                parts = target.relative_to(content).parts
                for length in range(1, len(parts)):
                    snapshot['/'.join(parts[:length])] = ['directory']
                key = '/'.join(parts)
                if entry.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    snapshot[key] = ['directory']
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                digest, file_size = hashlib.sha256(), 0
                with archive.open(entry) as source, target.open("xb") as output:
                    while chunk := source.read(64 * 1024):
                        written += len(chunk)
                        if written > self.max_bytes:
                            raise ProjectError("too_large", "ZIP exceeds import limits")
                        digest.update(chunk)
                        file_size += len(chunk)
                        output.write(chunk)
                snapshot[key] = ['file', file_size, digest.hexdigest()]
                if not is_project_metadata(target.name):
                    if kind == "dialogue":
                        found.append(target.relative_to(content).as_posix())
                    elif kind == "image":
                        graphics.append(target.relative_to(content).as_posix())
            return sorted(found), snapshot, sorted(graphics)
