"""Project statistics with explicit public/member access and current viewer data."""

from .edits import Actor, EditError


class ProjectStatistics:
    def __init__(self, work):
        self.work = work

    @staticmethod
    def authorize(work, actor, identity):
        if not isinstance(actor, Actor) or (
            actor.user_id is not None
            and (type(actor.user_id) is not int or not 0 < actor.user_id < 1 << 63)
        ):
            raise EditError("invalid", "Valid actor required")
        if not isinstance(identity, str) or not identity:
            raise EditError("invalid", "Project identity required")
        try:
            identity.encode("utf-8")
        except UnicodeEncodeError as error:
            raise EditError("invalid", "Project identity must be Unicode") from error
        project = work.projects.get(identity)
        if not project:
            raise EditError("not_found", "Project not found")
        user = (
            work.statistics.viewer(actor.user_id) if actor.user_id is not None else None
        )
        if actor.user_id is not None and (not user or not user["is_active"]):
            raise EditError("forbidden", "Active account required")
        if not project.metadata.get("stats_public") and not (
            user
            and (
                user["role"] == "admin"
                or work.projects.has_access(user["id"], project.id)
            )
        ):
            raise EditError("forbidden", "Statistics require project membership")
        from scriptneko.domain.module_access import require_module
        require_module(work.connection, actor.user_id, project.id, 'statistics', metadata=project.metadata)
        return project, user

    def read(self, actor, project_id, view):
        if view not in ("summary", "page"):
            raise EditError("invalid", "Unknown statistics view")
        with self.work() as work:
            project, user = self.authorize(work, actor, project_id)
            if view == "summary":
                data = work.statistics.summary(project.id)
            else:
                data = work.statistics.page(
                    project.id, user["id"] if user else None
                )
                data["username"] = user["username"] if user else None
        # Recheck authority after the potentially long aggregate, in a fresh read.
        with self.work() as work:
            self.authorize(work, actor, project_id)
        return dict(success=True, project_id=project_id, **data)

    def page_context(self, actor, project_id):
        """HTML presentation after the page adapter resolves its location."""
        with self.work() as work:
            project, user = self.authorize(work, actor, project_id)
            return dict(
                project_id=project.id,
                folder=project.folder,
                project_name=project.metadata.get("name") or project.folder,
                stats_public=bool(project.metadata.get("stats_public")),
                is_logged_in=user is not None,
            )
