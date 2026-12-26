"""Build an export outside SQLite and recheck authority before delivery."""

from .edits import Actor, EditError
from .ocr_patch import translation_table


class ProjectExports:
    def __init__(self, work, archive):
        self.work, self.archive = work, archive

    def authorized(self, work, actor, project_id, kind):
        project = work.projects.get(project_id)
        if not project:
            raise EditError("not_found", "Project not found")
        work.exports.authorize(actor, project, kind)
        return project

    def build(self, actor, project_id, kind):
        if kind not in ("edited", "output", "ocr"):
            raise EditError("invalid", "Unknown export kind")
        if not isinstance(actor, Actor) or (
            actor.user_id is not None
            and (type(actor.user_id) is not int or not 0 < actor.user_id < 1 << 63)
        ):
            raise EditError("invalid", "Valid actor required")
        for value in (project_id, actor.guest_key, actor.guest_stamp):
            if not isinstance(value, str):
                raise EditError("invalid", "Project and guest identity must be text")
            try:
                value.encode("utf-8")
            except UnicodeEncodeError as error:
                raise EditError("invalid", "Invalid Unicode identity") from error
        with self.work() as work:
            project = self.authorized(work, actor, project_id, kind)
            if kind == "ocr":
                # Read a single committed snapshot. Never use projected files
                # where an untranslated line can contain a source fallback.
                if project.metadata.get("_game_assets_import"):
                    raise EditError("not_found", "No screen OCR documents in this project")
                files = translation_table(work.exports.ocr_entries(project_id), screen_keys=True)
            else:
                files = work.exports.files(project_id)
        result = self.archive.build(project, kind, files)
        try:
            with self.work() as work:
                current = self.authorized(work, actor, project_id, kind)
                if (current.folder != project.folder
                        or current.metadata['templates'] != project.metadata['templates']):
                    raise EditError("conflict", "Project recipes changed; retry export")
        except BaseException:
            result.close()
            raise
        return result, project.folder
