"""Conditional, atomic administration of the project's feature flags."""

from hashlib import sha256
import json
import re
from .edits import EditError
from .project_admin import authorize_admin_project
from scriptneko.domain.module_access import module_allowed

DEFAULTS = {"allow_chat": True, "allow_user_uploads": True, "stats_public": False, "allow_graphics": False}


def snapshot(project):
    flags = {
        key: bool(project.metadata.get(key, default))
        for key, default in DEFAULTS.items()
    }
    revision = sha256(
        json.dumps([project.id, flags], sort_keys=True).encode()
    ).hexdigest()
    return dict(success=True, project_id=project.id, revision=revision, **flags)


class ProjectFeatures:
    def __init__(self, work):
        self.work = work

    @staticmethod
    def _snapshot(work, actor, project):
        # One authorized transaction binds the feature policy to this actor's
        # effective ceiling. This response field is never a writable flag.
        return snapshot(project) | {"graphics_available": module_allowed(
            work.connection, actor.user_id, project.id, "graphics",
            metadata=project.metadata,
        )}

    def read(self, actor, project_id):
        with self.work() as work:
            project = authorize_admin_project(work, actor, project_id)
            return self._snapshot(work, actor, project)

    def update(self, actor, project_id, values):
        if (
            not isinstance(values, dict)
            or set(values) != {*DEFAULTS, "revision"}
            or any(type(values[key]) is not bool for key in DEFAULTS)
            or not isinstance(values["revision"], str)
            or not re.fullmatch("[a-f0-9]{64}", values["revision"])
        ):
            raise EditError(
                "invalid", "All boolean feature flags and revision required"
            )
        desired = {key: values[key] for key in DEFAULTS}
        with self.work(write=True) as work:
            project = authorize_admin_project(work, actor, project_id)
            before = self._snapshot(work, actor, project)
            if all(before[key] == desired[key] for key in DEFAULTS):
                return before
            if before["revision"] != values["revision"]:
                raise EditError(
                    "conflict", "Project features changed; reload before saving", before
                )
            result = self._snapshot(work, actor, work.projects.patch(project_id, desired))
            work.commit()
            return result

    def chat_enabled(self, project_id):
        """Trusted delivery adapter query, never an alternative administration API."""
        with self.work() as work:
            project = work.projects.get(project_id)
            return bool(project and project.metadata.get("allow_chat", True))
