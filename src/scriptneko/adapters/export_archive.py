"""Bounded ZIP spool. Failed exports never become partial downloads."""

import os
from tempfile import SpooledTemporaryFile
from zipfile import ZipFile, ZIP_DEFLATED
from scriptneko.paths import within, components
from scriptneko.formats import FormatError
from scriptneko.services.edits import EditError


class ExportArchive:
    def __init__(
        self,
        root,
        exporter,
        *,
        max_bytes=1024**3,
        max_files=10000,
        max_file_bytes=64 * 1024**2,
        spool_bytes=8 * 1024**2,
    ):
        self.root, self.exporter = root, exporter
        self.max_bytes, self.max_files = max_bytes, max_files
        self.max_file_bytes, self.spool_bytes = max_file_bytes, spool_bytes

    def output_files(self, folder):
        directory = within(self.root, folder, "output")
        try:
            directory.stat()
        except FileNotFoundError:
            return []

        def fail(error):
            raise error

        result = []
        for parent, dirs, files in os.walk(directory, onerror=fail):
            dirs[:] = sorted(
                name
                for name in dirs
                if not os.path.islink(os.path.join(parent, name))
                and not os.path.isjunction(os.path.join(parent, name))
            )
            for name in sorted(files):
                if name.endswith(".progress"):
                    continue
                result.append(within(parent, name).relative_to(directory).as_posix())
                if len(result) > self.max_files:
                    raise EditError("too_large", "Export contains too many files")
        return result

    def build(self, project, kind, canonical):
        folder = project.folder
        try:
            spool = SpooledTemporaryFile(max_size=self.spool_bytes, mode="w+b")
        except OSError as error:
            raise EditError("unavailable", "Export storage unavailable") from error
        try:
            if kind == "ocr":
                from .ocr_export import write_patch
                write_patch(spool, canonical, self.max_files, self.max_file_bytes, self.max_bytes)
                spool.seek(0)
                return spool
            files = canonical if kind == "edited" else self.output_files(folder)
            if not files:
                raise EditError("not_found", "No files to export")
            if len(files) > self.max_files:
                raise EditError("too_large", "Export contains too many files")
            imported = set(canonical)
            total = 0
            names = set()
            with ZipFile(spool, "w", ZIP_DEFLATED) as archive:
                for key in files:
                    name = "/".join(components(key))
                    if name.casefold() in names:
                        raise EditError("conflict", "Conflicting paths in export")
                    names.add(name.casefold())
                    if key in imported:
                        data = self.exporter.artifact(project.id, canonical[key])["bytes"]
                        total += len(data)
                        if len(data) > self.max_file_bytes or total > self.max_bytes:
                            raise EditError("too_large", "Export exceeds size limit")
                        archive.writestr(name, data)
                    else:
                        path = within(self.root, folder, "output", key)
                        with (
                            path.open("rb") as source,
                            archive.open(name, "w") as target,
                        ):
                            before = os.fstat(source.fileno())
                            if before.st_size > self.max_file_bytes:
                                raise EditError(
                                    "too_large", "Output file exceeds size limit"
                                )
                            size = 0
                            while chunk := source.read(1024 * 1024):
                                size += len(chunk)
                                total += len(chunk)
                                if size > self.max_file_bytes or total > self.max_bytes:
                                    raise EditError(
                                        "too_large", "Export exceeds size limit"
                                    )
                                target.write(chunk)
                            after = path.stat()
                            if (before.st_size, before.st_mtime_ns, before.st_ino) != (
                                after.st_size,
                                after.st_mtime_ns,
                                after.st_ino,
                            ):
                                raise EditError(
                                    "conflict", "Output changed; retry export"
                                )
            spool.seek(0)
            return spool
        except BaseException as error:
            spool.close()
            if isinstance(error, FormatError):
                if error.diagnostic.code in {'storage', 'storage_limit'}:
                    raise EditError('unavailable', 'Export storage unavailable; retry after space is available') from error
                raise EditError(
                    "conflict",
                    "Cannot export current document; review source and recipe",
                ) from error
            if isinstance(error, EditError):
                raise
            if isinstance(error, (OSError, ValueError)):
                raise EditError("unavailable", "Export storage unavailable") from error
            raise
