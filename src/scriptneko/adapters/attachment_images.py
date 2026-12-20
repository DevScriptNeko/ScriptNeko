"""Bounded image buffers and journal-owned publication paths; no database access."""

import os
from pathlib import Path
from scriptneko.paths import within
from scriptneko.services.edits import EditError
from .image_validation import image_type, validate_upload, EXTENSIONS

MAX_BYTES = 8 * 1024 * 1024


class AttachmentImages:
    def __init__(self, projects, thumbnails):
        self.projects, self.thumbnails = projects, thumbnails

    def path(self, folder, entry_id, filename):
        return within(self.projects, folder, "attachments", str(entry_id), filename)

    def prepare(self, stream, filename):
        if (
            not isinstance(filename, str)
            or Path(filename).suffix.lower() not in EXTENSIONS
            or stream is None
        ):
            raise EditError("invalid", "Expected a PNG, JPEG, WEBP or GIF file")
        try:
            data = stream.read(MAX_BYTES + 1)
        except OSError as error:
            raise EditError("unavailable", "Could not read uploaded image") from error
        if len(data) > MAX_BYTES:
            raise EditError("too_large", "Image exceeds 8 MiB")
        mime = validate_upload(data)
        self.thumbnails(data, 'attachment', validated=True)
        return data, {
            "image/png": ".png",
            "image/jpeg": ".jpg",
            "image/webp": ".webp",
            "image/gif": ".gif",
        }[mime]

    def publish(self, row, data):
        try:
            target = self.path(row["storage_folder"], row["entry_id"], row["filename"])
            temporary = self.path(
                row["storage_folder"], row["entry_id"], "." + row["filename"] + ".part"
            )
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                with temporary.open("wb") as output:
                    output.write(data)
                    output.flush()
                    os.fsync(output.fileno())
                os.replace(temporary, target)
            finally:
                temporary.unlink(missing_ok=True)
        except (OSError, ValueError) as error:
            raise EditError(
                "unavailable", "Image publication failed; retry the same operation"
            ) from error

    def read(self, row):
        try:
            with self.path(
                row["storage_folder"], row["entry_id"], row["filename"]
            ).open("rb") as source:
                data = source.read(MAX_BYTES + 1)
        except FileNotFoundError as error:
            raise EditError("not_found", "Image file missing") from error
        except (OSError, ValueError) as error:
            raise EditError("unavailable", "Image storage unavailable") from error
        mime = image_type(data)
        if len(data) > MAX_BYTES or mime is None or row.get('size') is not None and len(data) != row['size']:
            raise EditError("not_found", "Image file is not supported")
        return data, mime

    def remove(self, row):
        self.path(row["storage_folder"], row["entry_id"], row["filename"]).unlink(
            missing_ok=True
        )
