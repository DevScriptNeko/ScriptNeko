"""Current administrator authority inside a project unit of work."""

from .edits import Actor, EditError


def authorize_admin_project(work, actor, project_id):
    if (
        not isinstance(actor, Actor)
        or type(actor.user_id) is not int
        or not 0 < actor.user_id < 1 << 63
    ):
        raise EditError("forbidden", "Administrator required")
    if not isinstance(project_id, str) or not project_id:
        raise EditError("invalid", "Project ID required")
    try:
        project_id.encode("utf-8")
    except UnicodeEncodeError as error:
        raise EditError("invalid", "Project ID must be Unicode") from error
    user = work.projects.user(actor.user_id)
    if not user or not user["is_active"] or user["role"] != "admin":
        raise EditError("forbidden", "Administrator required")
    project = work.projects.get(project_id)
    if not project:
        raise EditError("not_found", "Project not found")
    return project
