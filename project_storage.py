"""HTTP path validation with an explicit installation root."""
from werkzeug.exceptions import BadRequest


def components(value):
    from scriptneko.paths import components as validate
    try:
        return validate(value)
    except ValueError as exc:
        raise BadRequest(str(exc)) from exc


def within(root, *names):
    from scriptneko.paths import within as resolve
    try:
        return str(resolve(root, *names))
    except ValueError as exc:
        raise BadRequest(str(exc)) from exc


def project_path(projects_root, folder, *names):
    if len(components(folder)) != 1:
        raise BadRequest('Invalid project folder')
    project = within(projects_root, folder)
    return within(project, *names)
