"""Filesystem snapshots and atomic exports for pure format adapters."""

from abc import ABC, abstractmethod
import os
from pathlib import Path
import tempfile
from scriptneko.formats import FormatError
from scriptneko.formats.builtins import default_registry
from scriptneko.formats.recipes import validate_recipe


def atomic_write(path, content):
    path = Path(path)
    descriptor, temporary = tempfile.mkstemp(
        prefix=".format-", suffix=path.suffix, dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


class FileTemplate(ABC):
    @abstractmethod
    def extract_texts(self, filepath): ...
    @abstractmethod
    def save_translations(self, filepath, translations, output_path=None): ...
    @abstractmethod
    def get_progress(self, filepath): ...


class GenericFileTemplate(FileTemplate):
    def __init__(self, recipe_json, *, registry=None):
        self.recipe = validate_recipe(recipe_json)
        self.name = self.recipe["name"]
        self.description = self.recipe["description"]
        self.file_extension = self.recipe["file_extension"]
        self.template_type = self.recipe["template_type"]
        self.config = self.recipe["config"]
        self.registry = registry if registry is not None else default_registry()
        self.registry.get(self.template_type)

    def read(self, filepath):
        with open(filepath, "rb") as stream:
            # A 64 MiB read allocates that buffer even for a tiny dialogue file
            # on Windows. Read to EOF in bounded chunks, retaining the extra
            # byte that makes the registry reject oversized input.
            remaining, chunks = 64 * 1024 * 1024 + 1, []
            while remaining:
                chunk = stream.read(min(64 * 1024, remaining))
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
            raw = b''.join(chunks)
        return self.registry.parse(self.template_type, raw, self.config)

    def extract_editor_units(self, filepath):
        return [
            (u.key, u.gender, u.source, u.speaker, u.target)
            for u in self.read(filepath).units
        ]

    def extract_texts(self, filepath):
        return [
            (u.key, u.gender, u.source, u.speaker)
            for u in self.read(filepath).units
            if not (
                self.config.get("skip_existing_targets", False)
                and u.target
                and u.target.strip()
            )
        ]

    def render(self, document, translations):
        return self.registry.render(document, translations, self.config)

    def save_translations(self, filepath, translations, output_path=None):
        document = self.read(filepath)
        rendered = self.render(document, translations)
        atomic_write(output_path or filepath, rendered)
        return True

    def get_progress(self, filepath):
        units = self.read(filepath).units
        return sum(bool(u.target and u.target.strip()) for u in units), len(units)

    def match_summary(self, filepath):
        """Small classification facts; never retain parsed document contents."""
        try:
            units = self.read(filepath).units
        except FormatError, OSError:
            return None, None
        if not units:
            return None, None
        score = (
            sum(bool(u.speaker) for u in units) / len(units),
            len(units),
            len(units),
        )
        empty = not any(not (self.config.get("skip_existing_targets", False)
                             and u.target and u.target.strip()) for u in units)
        return score, empty

    def match_score(self, filepath):
        return self.match_summary(filepath)[0]

    def to_dict(self):
        return {
            "name": self.name,
            "description": self.description,
            "file_extension": self.file_extension,
            "type": "GenericFileTemplate",
            "template_type": self.template_type,
            "schema_version": self.recipe['schema_version'],
        }
