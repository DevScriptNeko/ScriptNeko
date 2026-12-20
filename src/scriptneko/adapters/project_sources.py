"""Read-only source discovery shared by editor sync and the file catalogue."""

import os
from scriptneko.paths import within
from scriptneko.languages import is_project_metadata
from scriptneko.services.edits import EditError

SKIP_DIRS = {"output", "output2", "__pycache__", ".git", "msg"}


def project_files(root, folder, templates, *, max_files=None):
    directory = within(root, folder)
    try:
        directory.stat()
    except FileNotFoundError:
        return []
    extensions = {t.file_extension.lower() for t in templates if t.file_extension}
    result = []

    def fail(error):
        raise error

    for parent, dirs, files in os.walk(directory, onerror=fail):
        dirs[:] = [
            name
            for name in dirs
            if name not in SKIP_DIRS
            and not os.path.islink(os.path.join(parent, name))
            and not os.path.isjunction(os.path.join(parent, name))
        ]
        for name in files:
            if is_project_metadata(name) or (
                extensions and not any(name.lower().endswith(ext) for ext in extensions)
            ):
                continue
            result.append(within(parent, name).relative_to(directory).as_posix())
            if max_files is not None and len(result) > max_files:
                raise EditError('too_large', 'Project exceeds source discovery file limits')
    return sorted(result)


class ProjectSources:
    def __init__(self, root, templates):
        self.root, self.templates = root, templates

    def scan(self, project):
        try:
            self.templates.load_definitions()
            recipes = self.templates.get_project_templates(project.public())
            return project_files(self.root, project.folder, recipes) if recipes else []
        except (OSError, ValueError) as error:
            raise EditError(
                "unavailable", "Project source files unavailable"
            ) from error
