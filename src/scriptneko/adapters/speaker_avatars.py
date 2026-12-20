"""Read-only historical speaker images for explicit migration evidence."""

import os
from scriptneko.paths import within
from scriptneko.services.edits import EditError
from scriptneko.services.speakers import speaker_id
from .image_validation import image_type

MAX_BYTES = 5 * 1024 * 1024


def destination(root, speaker):
    return within(
        root, ".avatars-v2", speaker_id(speaker) + ".image"
    )


class SpeakerImages:
    def __init__(self, projects):
        self.projects = projects

    def root(self, folder):
        return within(self.projects, folder, "postacie")

    def exists(self, folder, speaker):
        try:
            path = destination(self.root(folder), speaker)
            with path.open("rb") as source:
                return (
                    os.fstat(source.fileno()).st_size <= MAX_BYTES
                    and image_type(source.read(12)) is not None
                )
        except FileNotFoundError:
            return False
        except (OSError, ValueError) as error:
            raise EditError("unavailable", "Avatar storage unavailable") from error

    def read(self, folder, speaker):
        try:
            path = destination(self.root(folder), speaker)
            with path.open("rb") as source:
                data = source.read(MAX_BYTES + 1)
            mime = image_type(data)
            if mime is None or len(data) > MAX_BYTES:
                raise EditError("not_found", "Avatar is not a supported image")
            return data, mime
        except EditError:
            raise
        except FileNotFoundError as error:
            raise EditError("not_found", "Avatar not found") from error
        except (OSError, ValueError) as error:
            raise EditError("unavailable", "Avatar storage unavailable") from error
