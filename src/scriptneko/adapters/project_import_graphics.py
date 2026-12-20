"""Route staged originals through the existing authorized graphics pipeline."""

from hashlib import sha256
from pathlib import PurePosixPath

from scriptneko.domain.project_graphics import MAX_FILE_BYTES
from scriptneko.paths import within
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.projects import ProjectError


def import_error(error):
    code = error.code if error.code in {"invalid", "too_large", "unavailable", "conflict"} else "forbidden"
    return ProjectError(code, str(error))


class ProjectImportGraphics:
    def __init__(self, graphics):
        self.graphics = graphics

    def prepare(self, staged):
        """Decode/CRC/thumbnail outside the writer; keep only bounded facts in RAM."""
        prepared = []
        try:
            for name in staged.graphics:
                with within(staged.content, name).open("rb") as source:
                    image = self.graphics().images.prepare(
                        source, PurePosixPath(name).name, _expected_size=staged.snapshot[name][1])
                if staged.snapshot[name] != ["file", image["size"], image["sha256"]]:
                    raise ProjectError("conflict", "Staged graphic changed before validation")
                prepared.append((name, {key: value for key, value in image.items() if key != "content"}))
            return prepared
        except EditError as error:
            raise import_error(error) from error

    def publish(self, work, actor_id, project, staged, prepared, receipt):
        try:
            for name, facts in prepared:
                with within(staged.content, name).open("rb") as source:
                    content = source.read(min(facts["size"], MAX_FILE_BYTES) + 1)
                if len(content) != facts["size"] or sha256(content).hexdigest() != facts["sha256"]:
                    raise ProjectError("conflict", "Staged graphic changed before publication")
                operation = sha256(("project-source-image-v1\0" + project.id + "\0"
                                    + receipt["upload_id"] + "\0" + receipt["sha256"] + "\0" + name).encode()).hexdigest()[:32]
                self.graphics().import_asset_prepared_in_work(
                    work, Actor(actor_id), project.id,
                    {"operation_id": operation, "name": facts["filename"], "game_path": name,
                     "locale": receipt["source_locale"]}, facts | {"content": content})
        except EditError as error:
            raise import_error(error) from error
