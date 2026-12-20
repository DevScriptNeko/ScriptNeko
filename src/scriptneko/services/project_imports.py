"""Create-only source imports and explicit completion of project drafts."""

import re
from scriptneko.domain.project_intake import (IMPORT_KINDS, LEGACY_RECEIPT_FIELDS, import_kinds,
                                           source_import_graphics_only, source_import_summary)
from scriptneko.languages import LanguagePair
from .projects import ProjectsService, ProjectError, validate_metadata, validate_recipe_assignments


class ProjectImports:
    def __init__(self, work, storage, recipe_exists, default_provider, import_assets, *, native_empty_templates=None,
                 graphics=None):
        self.work = work
        self.storage = storage
        self.recipe_exists = recipe_exists
        self.default_provider = default_provider
        self.import_assets = import_assets
        self.native_empty_templates = native_empty_templates
        self.graphics = graphics

    def authorize(self, actor_id):
        """Keep authorization ahead of decoding multipart bodies in HTTP adapters."""
        with self.work() as work:
            ProjectsService._actor(work.projects, actor_id, admin=True)

    def upload(self, actor_id, values, stream=None, *, files=None):
        self.authorize(actor_id)
        if (stream is None) == (files is None):
            raise ProjectError("invalid", "Select exactly one ZIP or file collection")
        try:
            selected = import_kinds(values.get("import_kinds", list(IMPORT_KINDS)))
        except ValueError as error:
            raise ProjectError("invalid", str(error)) from error
        token = values.get("upload_id")
        if not isinstance(token, str) or not re.fullmatch(r"[a-f0-9]{32}", token):
            raise ProjectError(
                "invalid", "upload_id must contain 32 lowercase hexadecimal characters"
            )
        metadata = {key: values.get(key) for key in ("name", "folder")}
        metadata.update(
            status="draft",
            templates=[],
            engine=self.default_provider(),
            source_locale=values.get("source_locale", "en"),
            target_locale=values.get("target_locale", "pl"),
            prompt_mode="default",
        )
        validate_metadata(metadata)
        pair = LanguagePair.from_metadata(metadata)
        metadata.update(source_locale=pair.source, target_locale=pair.target)
        # Preserve replay of existing imports, but reject a new operation before
        # reading or staging archives on a known-incompatible filesystem.
        with self.work() as check:
            ProjectsService._actor(check.projects, actor_id, admin=True)
            previous = check.projects.at_location(metadata['folder'])
        if previous is None:
            self.storage.validate_filesystem()
        # Extraction does not hold the database writer lock. Authorization is
        # checked again before publishing any files or creating a record.
        staging = (self.storage.stage(stream, import_kinds=selected) if files is None
                   else self.storage.stage_files(files, import_kinds=selected))
        with staging as staged:
            receipt = {
                "version": 2,
                "upload_id": token,
                "sha256": staged.digest,
                "name": metadata["name"],
                "actor_id": actor_id,
                "import_kinds": selected,
                "graphics_count": len(staged.graphics),
                "dialogue_count": len(staged.files),
                "source_locale": pair.source,
                "target_locale": pair.target,
            }
            if selected == ["image"] and not staged.graphics:
                raise ProjectError("invalid", "No PNG/JPEG graphics match the selected import kinds")
            # Receipt replay does not decode or insert images a second time.
            with self.work() as check:
                ProjectsService._actor(check.projects, actor_id, admin=True)
                previous = check.projects.at_location(metadata["folder"])
            prepared = self.graphics.prepare(staged) if previous is None and staged.graphics and self.graphics else []
            if previous is None and staged.graphics and self.graphics is None:
                raise ProjectError("unavailable", "Project graphics import is unavailable")
            with self.work(write=True) as work:
                ProjectsService._actor(work.projects, actor_id, admin=True)
                existing = work.projects.at_location(metadata["folder"])
                if existing:
                    stored = existing.metadata.get("_archive_import")
                    if isinstance(stored, dict) and set(stored) == LEGACY_RECEIPT_FIELDS:
                        legacy = {key: receipt[key] for key in LEGACY_RECEIPT_FIELDS}
                        if (stored == legacy and selected == ["dialogue"] and not staged.graphics
                                and pair == LanguagePair.from_metadata(existing.metadata)):
                            # Explicit text-only replay upgrades evidence, never
                            # silently registers images from a historical ZIP.
                            existing = work.projects.patch(existing.id, {"_archive_import": receipt})
                            work.commit()
                            stored = receipt
                    if stored != receipt or source_import_summary(existing.metadata) != {
                            "import_kinds": selected, "graphics_count": len(staged.graphics),
                            "dialogue_count": len(staged.files)}:
                        raise ProjectError(
                            "conflict",
                            "Project folder already registered; resume the existing draft or choose a new folder",
                        )
                    staged.acknowledge(metadata["folder"], receipt)
                    return {"project": existing.public(), "files": staged.files,
                            **source_import_summary(existing.metadata)}, False
                # Recheck if the location changed during staging.
                self.storage.validate_filesystem()
                project = work.projects.create(metadata | {"_archive_import": receipt})
                self.import_assets(work, project, staged.content)
                if prepared:
                    self.graphics.publish(work, actor_id, project, staged, prepared, receipt)
                staged.prepare(project.folder, receipt)
                staged.publish(project.folder)
                work.commit()
                staged.keep()
                return {"project": project.public(), "files": staged.files,
                        **source_import_summary(project.metadata)}, True

    def finalize(self, actor_id, identity, templates):
        validate_recipe_assignments({'templates': templates})
        with self.work() as authorization:
            ProjectsService._actor(authorization.projects, actor_id, admin=True)
        with self.work() as check:
            project = ProjectsService._project(check.projects, actor_id, identity, admin=True)
            ordinary_image_only = source_import_graphics_only(project.metadata)
        if not templates and not (ordinary_image_only or self.native_empty_templates and self.native_empty_templates(actor_id, identity)):
            raise ProjectError(
                "invalid", "Select a nonempty array of unique recipe names"
            )
        with self.work(write=True) as work:
            ProjectsService._actor(work.projects, actor_id, admin=True)
            project = work.projects.get(identity)
            if not project:
                raise ProjectError("not_found", "Project not found")
            if any(not self.recipe_exists(name) for name in templates):
                raise ProjectError("invalid", "Selected recipe does not exist")
            if project.metadata.get("status", "active") != "draft":
                if (
                    project.metadata.get("status", "active") == "active"
                    and project.public()["templates"] == templates
                ):
                    return project.public()
                raise ProjectError("conflict", "Only a draft project can be finalized")
            result = work.projects.patch(
                identity,
                {"templates": templates, "status": "active"},
            )
            work.commit()
            return result.public()
