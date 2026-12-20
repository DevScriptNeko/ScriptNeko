"""Validated task images; arbitrary attachments remain downloads only.

Call after authorization and bounded reads, outside the core write transaction.
Original bytes stay in TaskRepository; derivatives share the disposable cache.
"""
from pathlib import PurePath

from scriptneko.services.edits import EditError
from .image_validation import image_type, validate_upload


IMAGE_EXTENSIONS = {
    '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
    '.webp': 'image/webp', '.gif': 'image/gif',
}


class TaskMedia:
    def __init__(self, thumbnails):
        self.thumbnails = thumbnails

    def prepare(self, data, filename):
        expected = IMAGE_EXTENSIONS.get(PurePath(filename).suffix.lower())
        if expected is None:
            # SVG/HTML and unknown files never become inline documents.
            return None
        if image_type(data) != expected:
            raise EditError('invalid', 'Image content does not match its extension')
        mime = validate_upload(data)
        self.thumbnails(data, 'attachment', validated=True)
        return mime

    def thumbnail(self, data):
        content, mime, _ = self.thumbnails(data, 'attachment')
        return content, mime
