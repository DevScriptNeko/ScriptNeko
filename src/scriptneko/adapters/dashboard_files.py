"""Filesystem hints for the dashboard; durable job state takes precedence."""

import os
from threading import RLock
from scriptneko.paths import within
from scriptneko.languages import is_project_metadata
from scriptneko.services.projects import ProjectError
from .queue_baselines import file_state, recipe_digest


class DashboardFiles:
    def __init__(self, root, templates):
        self.root = root
        self.templates = templates
        self.states = {}
        self.fingerprints = {}
        self.lock = RLock()

    @staticmethod
    def empty(filepath, template):
        try:
            return len(template.extract_texts(str(filepath))) == 0
        except Exception:
            # An unreadable/invalid input must remain visible for diagnostics.
            return False

    def scan(self, projects, recipe_names, baselines):
        with self.lock:
            return self._scan(projects, recipe_names, baselines)

    def _scan(self, projects, recipe_names, baselines):
        overrides = {}
        matched = set()
        recipe_hashes = {}
        for project in projects:
            folder = project["folder"]
            project_id = project['id']
            try:
                root = within(self.root, folder)
                recipes = self.templates.get_project_templates(project)
                suffixes = tuple(recipe.file_extension.lower() for recipe in recipes if recipe.file_extension)
                if suffixes and root.is_dir():

                    def fail(error):
                        raise error

                    for directory, dirs, files in os.walk(root, onerror=fail):
                        dirs[:] = [
                            name
                            for name in dirs
                            if name != "output"
                            and not os.path.islink(os.path.join(directory, name))
                            and not os.path.isjunction(os.path.join(directory, name))
                        ]
                        for name in files:
                            if is_project_metadata(name):
                                continue
                            if not name.lower().endswith(suffixes):
                                continue
                            path = within(directory, name)
                            relative = path.relative_to(root).as_posix()
                            key = (project_id, relative)
                            recipe = self.templates.match_file(project, str(path), recipe_names.get(key))
                            if not recipe:
                                continue
                            matched.add(key)
                            stat = path.stat()
                            if recipe not in recipe_hashes:
                                recipe_hashes[recipe] = recipe_digest(recipe.recipe)
                            fingerprint = (folder, stat.st_mtime_ns, stat.st_size, recipe_hashes[recipe])
                            if key not in self.states or self.fingerprints.get(key) != fingerprint:
                                summary = getattr(self.templates, 'file_empty_summary', None)
                                empty = summary(project, str(path), recipe) if summary else None
                                self.states[key] = {
                                    "status": "empty" if (self.empty(path, recipe) if empty is None else empty) else "pending",
                                    "progress": 0, "error": None,
                                }
                                self.fingerprints[key] = fingerprint
                            baseline = file_state(path, recipe, baselines.get(key))
                            if baseline is not None:
                                overrides[key] = baseline
            except (OSError, ValueError) as error:
                raise ProjectError(
                    "unavailable", "Project files unavailable"
                ) from error
        visible = {project['id'] for project in projects}
        # Prune once per scan, not once per project over the whole shared cache.
        # Invisible projects belong to another actor's snapshot and stay intact.
        for key in list(self.states):
            if key[0] in visible and key not in matched and self.states[key].get('status') != 'processing':
                self.states.pop(key, None)
                self.fingerprints.pop(key, None)
        return {key: dict(overrides.get(key, value)) for key, value in list(self.states.items()) if key[0] in visible}

    def invalidate(self, project_id):
        with self.lock:
            for key in list(self.states):
                if key[0] == project_id:
                    self.states.pop(key, None)
                    self.fingerprints.pop(key, None)
