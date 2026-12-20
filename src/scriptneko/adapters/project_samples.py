"""Read samples through the format registry, using configured character context."""

import os
import random
from scriptneko.paths import within
from scriptneko.languages import is_project_metadata
from scriptneko.services.projects import ProjectError


class ProjectSamples:
    def __init__(self, root, templates):
        self.root, self.templates = root, templates

    def __call__(self, metadata, characters, target_id):
        try:
            root = within(self.root, metadata["folder"])
            if not root.is_dir():
                raise ProjectError("not_found", "Project files not found")
            if not self.templates.get_project_templates(metadata):
                raise ProjectError("not_found", "Project recipes not found")
            candidates = []

            def fail(error):
                raise error

            for directory, dirs, names in os.walk(root, onerror=fail):
                dirs[:] = sorted(
                    name
                    for name in dirs
                    if name != "output"
                    and not os.path.islink(os.path.join(directory, name))
                    and not os.path.isjunction(os.path.join(directory, name))
                )
                for name in sorted(names):
                    if is_project_metadata(name):
                        continue
                    path = within(directory, name)
                    recipe = self.templates.get_template_for_file(metadata, str(path))
                    if recipe:
                        candidates.append((path, recipe))
                if not target_id and len(candidates) >= 100:
                    break
            if not target_id:
                random.shuffle(candidates)
                candidates = candidates[:21]
            for path, recipe in candidates:
                try:
                    units = recipe.extract_texts(str(path))
                except Exception as error:
                    raise ProjectError(
                        "unavailable", "Sample document could not be parsed"
                    ) from error
                unit = (
                    next(
                        (row for row in units if str(row[0]) == target_id.strip()), None
                    )
                    if target_id
                    else random.choice(units)
                    if units
                    else None
                )
                if unit:
                    identity, gender, text, speaker = unit
                    if gender not in {"M", "F"}:
                        character = next(
                            (
                                row
                                for row in characters
                                if row["name"].strip().lower()
                                == (speaker or "").strip().lower()
                            ),
                            None,
                        )
                        if character:
                            gender = character["gender"]
                            if not speaker:
                                speaker = "[[CSV_DEFAULT]] " + character["desc"]
                    return {
                        "id": identity,
                        "gender": gender,
                        "text": text,
                        "speaker": speaker,
                        "filename": path.relative_to(root).as_posix(),
                    }
            raise ProjectError("not_found", "Sample dialogue not found")
        except (OSError, ValueError) as error:
            if isinstance(error, ProjectError):
                raise
            raise ProjectError(
                "unavailable", "Project sample files unavailable"
            ) from error
