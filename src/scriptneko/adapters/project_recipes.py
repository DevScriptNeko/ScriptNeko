"""Instance-owned recipe selection using explicit catalog, store and formats."""
import os
from typing import List
from scriptneko.adapters.format_files import GenericFileTemplate
from .queue_baselines import recipe_digest


class ProjectRecipes:
    def __init__(self, *, catalog, store):
        self.catalog = catalog
        self.store = store
        self.registry = store.registry
        self.templates: dict[str, GenericFileTemplate] = {}
        self._file_template_cache = {}
        self.file_recipe = None  # Persisted per-file choice supplied by composition.
        self.load_definitions()

    def load_definitions(self):
        # Hold the shared lock through publication, not only the filesystem scan.
        # Otherwise a slow older reload could replace a newer successful save.
        with self.store.lock:
            self._load_definitions()

    def _load_definitions(self):
        from scriptneko.services.recipes import RecipeError
        definitions = {}
        try:
            recipes = self.store.definitions()
        except (RecipeError, OSError):
            # A corrupt/ambiguous catalog must never publish a partial registry.
            recipes = []
        for recipe_data in recipes:
            try:
                new_template = GenericFileTemplate(recipe_data, registry=self.registry)
                definitions[new_template.name] = new_template
            except Exception:
                # A disabled format plugin leaves its recipe editable in Recipes/v1.
                continue
        # Requests may reload concurrently. Readers must always see a complete
        # registry, never the transient empty dictionary during file I/O.
        self.templates = definitions
        self._file_template_cache = {}

    def register_template(self, name, template): self.templates[name] = template
    def get_template(self, name): return self.templates.get(name)
    def list_templates(self): return [t.to_dict() for t in self.templates.values()]
    def list_projects(self): return self.catalog.list()

    def get_project_template_names(self, project) -> List[str]:
        """Read assigned recipes in their persisted priority order."""
        project = self.get_project(project) if isinstance(project, str) else project
        if not project:
            return []
        return list(project['templates'])

    def get_project_templates(self, project) -> List[GenericFileTemplate]:
        return [self.templates[name] for name in self.get_project_template_names(project)
                if name in self.templates]

    def get_template_for_file(self, project, filepath: str):
        name = self.file_recipe(project, filepath) if self.file_recipe else None
        return self.match_file(project, filepath, name)

    def _file_candidates(self, project, filepath):
        path_lower = str(filepath or '').lower()
        return [template for template in self.get_project_templates(project)
                if template.file_extension and path_lower.endswith(template.file_extension.lower())]

    @staticmethod
    def _candidate_signature(candidates):
        result = []
        for template in candidates:
            try:
                digest = recipe_digest(template.recipe)
            except (AttributeError, TypeError, ValueError):
                # Match-score-only community templates need no new protocol.
                digest = None
            result.append((template, digest))
        return tuple(result)

    @staticmethod
    def _supports_summary(template):
        return (getattr(template.match_score, '__func__', None) is GenericFileTemplate.match_score
                and getattr(template.extract_texts, '__func__', None) is GenericFileTemplate.extract_texts
                and getattr(getattr(template, 'match_summary', None), '__func__', None)
                is GenericFileTemplate.match_summary)

    @staticmethod
    def _match_summary(template, filepath):
        if ProjectRecipes._supports_summary(template):
            return template.match_summary(filepath)
        return template.match_score(filepath), None

    def _remember_match(self, cache_key, stamp, signature, name, empty=None):
        if cache_key:
            try:
                current = os.stat(cache_key)
                if (current.st_mtime_ns, current.st_size) == stamp:
                    # Only tiny facts join the existing path cache entry.
                    self._file_template_cache[cache_key] = (stamp, signature, name, empty)
            except OSError:
                pass

    def file_empty_summary(self, project, filepath, template):
        """Reuse stable classification; changed inputs use the normal parser."""
        if not self._supports_summary(template):
            return None
        try:
            stat = os.stat(filepath)
            signature = self._candidate_signature(self._file_candidates(project, filepath))
            cached = self._file_template_cache.get(os.path.abspath(filepath))
            if (cached and len(cached) > 3
                    and cached[:2] == ((stat.st_mtime_ns, stat.st_size), signature)
                    and cached[2] == template.name):
                return cached[3]
        except OSError:
            pass
        return None

    def match_file(self, project, filepath: str, recipe_name=None):
        """Choose an assigned template for a file.

        Extension is the primary discriminator.  If several assigned recipes use
        the same extension, their assignment order is the priority order and we
        prefer the first recipe that actually extracts at least one unit.
        """
        candidates = self._file_candidates(project, filepath)
        if recipe_name:
            return next((template for template in candidates if template.name == recipe_name), None)
        if not candidates:
            return None
        signature = self._candidate_signature(candidates)
        if len(candidates) == 1:
            selected = candidates[0]
            # A JSON extension alone is not proof that the JSON has the recipe's
            # structure. This keeps unrelated files such as names.json out.
            if selected.template_type == 'json' and os.path.isfile(filepath):
                cache_key, stamp = None, None
                try:
                    stat = os.stat(filepath)
                    cache_key = os.path.abspath(filepath)
                    stamp = (stat.st_mtime_ns, stat.st_size)
                    cached = self._file_template_cache.get(cache_key)
                    if cached and cached[:2] == (stamp, signature):
                        cached_name = cached[2]
                        return self.templates.get(cached_name) if cached_name else None
                except OSError:
                    cache_key = None
                score, empty = self._match_summary(selected, filepath)
                if score is None:
                    self._remember_match(cache_key, stamp, signature, '')
                    return None
                self._remember_match(cache_key, stamp, signature, selected.name, empty)
            return selected
        cache_key, stamp, empty = None, None, None
        if os.path.isfile(filepath):
            try:
                stat = os.stat(filepath)
                # One classification per path, rather than accumulating every
                # mtime version during a long editing session. Candidate objects
                # also prevent an older in-flight reload from poisoning a new one.
                cache_key = os.path.abspath(filepath)
                stamp = (stat.st_mtime_ns, stat.st_size)
                cached = self._file_template_cache.get(cache_key)
                if cached and cached[:2] == (stamp, signature):
                    cached_name = cached[2]
                    return self.templates.get(cached_name) if cached_name else None
            except OSError:
                cache_key = None
            scored = []
            for order, template in enumerate(candidates):
                try:
                    score, empty = self._match_summary(template, filepath)
                    if score is not None:
                        scored.append((score, -order, template, empty))
                except Exception:
                    continue
            if not scored:
                return None
            _, _, selected, empty = max(scored, key=lambda item: (item[0], item[1]))
        else:
            # No content is available to disambiguate; assignment order is the
            # only safe deterministic fallback for callers passing a virtual path.
            selected = candidates[0]
        self._remember_match(cache_key, stamp, signature, selected.name, empty)
        return selected

    def get_project(self, project_id):
        return self.catalog.get(project_id)
