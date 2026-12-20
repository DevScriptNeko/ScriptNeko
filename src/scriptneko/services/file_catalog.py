"""Read-only file inventory and entry navigation with current project authority."""

from .edits import Actor, EditError


class FileCatalog:
    def __init__(self, work, sources, *, hidden_files=None):
        self.work, self.sources = work, sources
        self.hidden_files = hidden_files

    @staticmethod
    def authorize(repo, actor, project_id):
        if not isinstance(actor, Actor) or (
            actor.user_id is not None
            and (
                type(actor.user_id) is not int or not 0 < actor.user_id <= (1 << 63) - 1
            )
        ):
            raise EditError("invalid", "Valid actor required")
        for value in (project_id, actor.guest_key, actor.guest_stamp):
            if not isinstance(value, str):
                raise EditError("invalid", "Project and guest identity must be text")
            try:
                value.encode("utf-8")
            except UnicodeEncodeError as error:
                raise EditError(
                    "invalid", "Project and guest identity must be Unicode"
                ) from error
        if not project_id:
            raise EditError("invalid", "Project ID required")
        return repo.authorize(actor, project_id)

    @staticmethod
    def source_settings(project):
        return project.folder, project.metadata['templates'], project.metadata.get('_game_assets_import')

    def _inventory(self, project):
        disk = self.sources.scan(project)
        hidden = self.hidden_files(project) if self.hidden_files is not None else frozenset()
        return [key for key in disk if key not in hidden], hidden

    def scan(self, project):
        """The same source scope used by editor navigation and AI planning."""
        return self._inventory(project)[0]

    def list(self, actor, project_id):
        with self.work() as work:
            self.authorize(work.files, actor, project_id)
            project = work.projects.get(project_id)
        # Never hold a SQLite read lock while walking disk or loading recipes.
        # Native archives retain command-only scenarios for byte-identical
        # export. Hide only that explicit immutable source scope; ordinary
        # empty documents and files added later keep their usual behaviour.
        disk, hidden = self._inventory(project)
        with self.work() as work:
            self.authorize(work.files, actor, project_id)
            current = work.projects.get(project_id)
            if self.source_settings(current) != self.source_settings(project):
                raise EditError(
                    "conflict", "Project source settings changed; refresh the file list"
                )
            stored = work.files.files(current.id)
        stored = {key: value for key, value in stored.items() if key not in hidden}
        found = set(disk)
        files = []
        for key in disk + [
            key for key in stored if key not in found
        ]:
            row = stored.get(
                key,
                {
                    "file_key": key,
                    "document_id": None,
                    "workflow_revision": 0,
                    "entry_count": 0,
                    "translated_count": 0,
                    "synced": False,
                    "status": "incomplete",
                    "pipeline_status": "untranslated",
                    "assigned_to": None,
                    "has_attachment": False,
                },
            )
            files.append(row | {"missing": key not in found})
        return {"success": True, "project_id": project_id, "files": files}

    def locate(self, actor, project_id, entry_id):
        if type(entry_id) is not int or not 0 < entry_id <= (1 << 63) - 1:
            raise EditError("invalid", "Positive entry ID required")
        with self.work() as work:
            self.authorize(work.files, actor, project_id)
            entry = work.files.entry(entry_id)
            if not entry or entry["project_id"] != project_id:
                raise EditError("not_found", "Entry not found in project")
            return {
                "success": True,
                "project_id": project_id,
                "document_id": entry["document_id"],
                "file_key": entry["file_key"],
                "entry_id": entry["id"],
                "unit_id": entry["unit_id"],
            }
